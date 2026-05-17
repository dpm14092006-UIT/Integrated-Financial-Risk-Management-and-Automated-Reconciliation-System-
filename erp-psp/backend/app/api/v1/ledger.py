from datetime import date
from decimal import Decimal
from typing import Annotated, Optional
from uuid import UUID

import duckdb
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from app.core.dependencies import get_db, get_event_publisher
from app.core.event_publisher import EventPublisher
from app.core.rbac import Role, get_current_user, require_role
from app.schemas.ledger import (
    AccountStatement,
    AuditTrailRow,
    BalanceSheet,
    BlacklistEntry,
    BlacklistEntryCreate,
    CashFlowStatement,
    FiscalPeriod,
    FiscalPeriodCloseRequest,
    FiscalPeriodCloseResult,
    FiscalPeriodUnlockRequest,
    IncomeStatement,
    JournalApproveRequest,
    JournalEntry,
    JournalEntryCreate,
    JournalEntryDraftCreate,
    JournalRejectRequest,
    JournalReverseRequest,
    ReportDrilldown,
    SubledgerReconciliation,
    TrialBalance,
    VASReportPackage,
)
from app.services import audit_service, governance_service
from app.services.fx_service import get_fx_rate, run_fx_revaluation
from app.services.ledger_service import (
    approve_journal,
    close_fiscal_period,
    create_draft,
    create_reversing_entry,
    get_account_statement,
    get_ap_gl_reconciliation,
    get_ar_gl_reconciliation,
    get_balance_sheet,
    get_cash_flow_statement,
    get_income_statement,
    get_report_drilldown,
    get_trial_balance,
    get_vas_report_package,
    lock_fiscal_period,
    post_journal_entry,
    publish_journal_posted_if_large,
    reject_journal,
    unlock_fiscal_period,
)

router = APIRouter(tags=["ledger"])


def _csv_response(filename: str, rows: list[list[object]]) -> Response:
    def esc(value: object) -> str:
        text = "" if value is None else str(value)
        return '"' + text.replace('"', '""') + '"'

    body = "\ufeff" + "\n".join(",".join(esc(cell) for cell in row) for row in rows)
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── JOURNAL ENTRIES ───────────────────────────────────────────────────────────

@router.post(
    "/journal-entries/draft",
    response_model=JournalEntry,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
    summary="Tạo draft journal entry (cần approval)",
)
async def create_draft_journal(
    payload: JournalEntryDraftCreate,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    from app.schemas.ledger import JournalEntryCreate as _JECreate
    # Build full create object với created_by từ JWT
    entry_data = _JECreate(
        entry_date=payload.entry_date,
        document_date=payload.document_date,
        posting_date=payload.posting_date,
        reference=payload.reference,
        description=payload.description,
        created_by=current_user["sub"],
        company_code=payload.company_code,
        business_area=payload.business_area,
        lines=payload.lines,
    )
    return create_draft(conn, entry_data, created_by=current_user["sub"])


@router.post(
    "/journal-entries",
    response_model=JournalEntry,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.ADMIN))],
    summary="Post journal entry trực tiếp (chỉ ADMIN/system)",
)
async def create_journal_entry(
    payload: JournalEntryCreate,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    publisher: Annotated[EventPublisher, Depends(get_event_publisher)],
):
    entry = post_journal_entry(conn, payload, auto_post=True)
    await publish_journal_posted_if_large(publisher, entry)
    return entry


@router.patch(
    "/journal-entries/{entry_id}/approve",
    response_model=JournalEntry,
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    summary="Approve journal entry (maker-checker: không được approve entry của chính mình)",
)
async def approve_journal_entry(
    entry_id: UUID,
    payload: JournalApproveRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    publisher: Annotated[EventPublisher, Depends(get_event_publisher)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        entry = approve_journal(
            conn,
            entry_id,
            approved_by=current_user["sub"],
            approver_role=current_user.get("role"),
            reason=payload.reason,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    await publish_journal_posted_if_large(publisher, entry)
    return entry


@router.patch(
    "/journal-entries/{entry_id}/reject",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    summary="Reject journal entry",
)
async def reject_journal_entry(
    entry_id: UUID,
    payload: JournalRejectRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        reject_journal(conn, entry_id, rejected_by=current_user["sub"], reason=payload.reason)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {"detail": "Journal entry đã bị từ chối"}


@router.post(
    "/journal-entries/{entry_id}/reverse",
    response_model=JournalEntry,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    summary="Tạo reversing entry (đảo bút toán)",
)
async def reverse_journal_entry(
    entry_id: UUID,
    payload: JournalReverseRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        return create_reversing_entry(
            conn,
            entry_id,
            created_by=current_user["sub"],
            reversal_date=payload.reversal_date,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/journal-entries",
    response_model=list[JournalEntry],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE))],
    summary="Danh sách journal entries (lọc theo status, ngày)",
)
async def list_journal_entries(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    status_filter: Optional[str] = Query(None, alias="status"),
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    conditions = []
    params = []

    if status_filter:
        conditions.append("e.status = ?")
        params.append(status_filter)
    if from_date:
        conditions.append("e.entry_date >= ?")
        params.append(from_date)
    if to_date:
        conditions.append("e.entry_date <= ?")
        params.append(to_date)

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    rows = conn.execute(
        f"""
        SELECT e.id, e.entry_date, e.reference, e.description, e.created_by,
               e.status, e.posting_date, e.fiscal_period_id,
               e.approved_by, e.approved_at, e.rejected_by, e.rejection_reason,
               e.approval_level_required, e.is_reversing, e.original_entry_id,
               e.created_at, e.document_date, e.company_code, e.business_area
        FROM journal_entries e
        {where}
        ORDER BY e.entry_date DESC, e.created_at DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()

    entry_ids = [r[0] for r in rows]
    lines_by_entry: dict = {}
    if entry_ids:
        placeholders = ", ".join("?" for _ in entry_ids)
        all_lines = conn.execute(
            f"""
            SELECT id, entry_id, account_id, debit, credit, currency, exchange_rate, memo
            FROM journal_lines WHERE entry_id IN ({placeholders})
            """,
            [str(eid) for eid in entry_ids],
        ).fetchall()
        for lr in all_lines:
            lines_by_entry.setdefault(str(lr[1]), []).append({
                "id": lr[0], "entry_id": lr[1], "account_id": lr[2],
                "debit": lr[3], "credit": lr[4], "currency": lr[5],
                "exchange_rate": lr[6], "memo": lr[7],
            })

    result = []
    for r in rows:
        result.append(JournalEntry(
            id=r[0], entry_date=r[1], reference=r[2], description=r[3],
            created_by=r[4], status=r[5], posting_date=r[6], fiscal_period_id=r[7],
            approved_by=r[8], approved_at=r[9], rejected_by=r[10],
            rejection_reason=r[11], approval_level_required=r[12],
            is_reversing=bool(r[13]), original_entry_id=r[14],
            created_at=r[15], document_date=r[16],
            company_code=r[17] or "PSP_VN", business_area=r[18] or "PAYMENTS",
            lines=lines_by_entry.get(str(r[0]), []),
        ))
    return result


# ── TRIAL BALANCE / ACCOUNT STATEMENT ────────────────────────────────────────

@router.get(
    "/trial-balance",
    response_model=TrialBalance,
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def read_trial_balance(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    as_of: date = Query(...),
    currency: str = Query(default="VND"),
    ledger_code: str = Query(default="VAS"),
):
    return get_trial_balance(conn, as_of=as_of, currency=currency, ledger_code=ledger_code.upper())


@router.get(
    "/accounts/{account_id}/statement",
    response_model=AccountStatement,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def read_account_statement(
    account_id: UUID,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    from_date: date = Query(...),
    to_date: date = Query(...),
):
    return get_account_statement(conn, account_id=account_id, from_date=from_date, to_date=to_date)


@router.get(
    "/reports/balance-sheet",
    response_model=BalanceSheet,
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def read_balance_sheet(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    as_of: date = Query(...),
    currency: str = Query(default="VND"),
    ledger_code: str = Query(default="VAS"),
):
    return get_balance_sheet(conn, as_of=as_of, currency=currency, ledger_code=ledger_code.upper())


@router.get(
    "/reports/income-statement",
    response_model=IncomeStatement,
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def read_income_statement(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    from_date: date = Query(...),
    to_date: date = Query(...),
    currency: str = Query(default="VND"),
    ledger_code: str = Query(default="VAS"),
):
    return get_income_statement(conn, from_date=from_date, to_date=to_date, currency=currency, ledger_code=ledger_code.upper())


@router.get(
    "/reports/cash-flow",
    response_model=CashFlowStatement,
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def read_cash_flow(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    from_date: date = Query(...),
    to_date: date = Query(...),
    currency: str = Query(default="VND"),
    ledger_code: str = Query(default="VAS"),
):
    return get_cash_flow_statement(conn, from_date=from_date, to_date=to_date, currency=currency, ledger_code=ledger_code.upper())


@router.get(
    "/reports/vas-package",
    response_model=VASReportPackage,
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
    summary="VAS report package cho fintech/PSP: TB, B/S, P/L, C/F và mapping tài khoản VAS",
)
async def read_vas_report_package(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    from_date: date = Query(...),
    to_date: date = Query(...),
    currency: str = Query(default="VND"),
    company_code: str = Query(default="PSP_VN"),
    ledger_code: str = Query(default="VAS"),
):
    return get_vas_report_package(
        conn,
        from_date=from_date,
        to_date=to_date,
        currency=currency,
        company_code=company_code,
        ledger_code=ledger_code.upper(),
    )


@router.get(
    "/reports/{report_name}/drilldown",
    response_model=ReportDrilldown,
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.COMPLIANCE))],
    summary="Drill-down từ báo cáo tài chính về journal line và source transaction/invoice/bill/reconciliation",
)
async def read_report_drilldown(
    report_name: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    from_date: date = Query(...),
    to_date: date = Query(...),
    currency: str = Query(default="VND"),
    account_code: Optional[str] = Query(None),
    limit: int = Query(500, ge=1, le=2000),
):
    return get_report_drilldown(
        conn,
        report_name=report_name,
        from_date=from_date,
        to_date=to_date,
        currency=currency,
        account_code=account_code,
        limit=limit,
    )


@router.get(
    "/reports/ar-gl-reconciliation",
    response_model=SubledgerReconciliation,
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def read_ar_gl_reconciliation(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    as_of: date = Query(...),
    currency: str = Query(default="VND"),
):
    return get_ar_gl_reconciliation(conn, as_of=as_of, currency=currency)


@router.get(
    "/reports/ap-gl-reconciliation",
    response_model=SubledgerReconciliation,
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def read_ap_gl_reconciliation(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    as_of: date = Query(...),
    currency: str = Query(default="VND"),
):
    return get_ap_gl_reconciliation(conn, as_of=as_of, currency=currency)


@router.get(
    "/reports/{report_name}/export.csv",
    response_class=Response,
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def export_financial_report_csv(
    report_name: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    as_of: Optional[date] = Query(None),
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    currency: str = Query(default="VND"),
    ledger_code: str = Query(default="VAS"),
):
    if report_name == "trial-balance":
        if not as_of:
            raise HTTPException(status_code=400, detail="as_of is required")
        report = get_trial_balance(conn, as_of=as_of, currency=currency, ledger_code=ledger_code.upper())
        rows = [["code", "name", "account_type", "total_debit", "total_credit", "net_balance"]]
        rows += [[r.code, r.name, r.account_type, r.total_debit, r.total_credit, r.net_balance] for r in report.rows]
        rows.append(["TOTAL", "", "", report.total_debit, report.total_credit, "BALANCED" if report.is_balanced else "DIFFERENCE"])
        return _csv_response(f"trial-balance-{as_of}.csv", rows)
    if report_name == "balance-sheet":
        if not as_of:
            raise HTTPException(status_code=400, detail="as_of is required")
        report = get_balance_sheet(conn, as_of=as_of, currency=currency, ledger_code=ledger_code.upper())
        rows = [["section", "code", "label", "amount"]]
        rows += [["ASSET", r.code, r.label, r.amount] for r in report.assets]
        rows += [["LIABILITY", r.code, r.label, r.amount] for r in report.liabilities]
        rows += [["EQUITY", r.code, r.label, r.amount] for r in report.equity]
        rows.append(["CHECK", "", "Assets = Liabilities + Equity", report.accounting_equation_balanced])
        return _csv_response(f"balance-sheet-{as_of}.csv", rows)
    if report_name == "income-statement":
        if not from_date or not to_date:
            raise HTTPException(status_code=400, detail="from_date and to_date are required")
        report = get_income_statement(conn, from_date=from_date, to_date=to_date, currency=currency, ledger_code=ledger_code.upper())
        rows = [["section", "code", "label", "amount"]]
        rows += [["REVENUE", r.code, r.label, r.amount] for r in report.revenue]
        rows += [["EXPENSE", r.code, r.label, r.amount] for r in report.expenses]
        rows.append(["NET_INCOME", "", "Revenue - Expenses", report.net_income])
        return _csv_response(f"income-statement-{from_date}-{to_date}.csv", rows)
    if report_name == "cash-flow":
        if not from_date or not to_date:
            raise HTTPException(status_code=400, detail="from_date and to_date are required")
        report = get_cash_flow_statement(conn, from_date=from_date, to_date=to_date, currency=currency, ledger_code=ledger_code.upper())
        rows = [["section", "code", "label", "amount"]]
        rows += [["OPERATING", r.code, r.label, r.amount] for r in report.operating]
        rows += [["INVESTING", r.code, r.label, r.amount] for r in report.investing]
        rows += [["FINANCING", r.code, r.label, r.amount] for r in report.financing]
        rows.append(["NET_CASH_FLOW", "", "Operating + Investing + Financing", report.net_cash_flow])
        return _csv_response(f"cash-flow-{from_date}-{to_date}.csv", rows)
    if report_name == "vas-package":
        if not from_date or not to_date:
            raise HTTPException(status_code=400, detail="from_date and to_date are required")
        report = get_vas_report_package(conn, from_date=from_date, to_date=to_date, currency=currency, ledger_code=ledger_code.upper())
        rows = [["section", "code", "label", "account_type", "amount", "vas_code", "vas_label"]]
        mapping_by_code = {m.account_code: m for m in report.mappings}
        rows += [
            ["TRIAL_BALANCE", r.code, r.name, r.account_type, r.net_balance, mapping_by_code.get(r.code).vas_code if mapping_by_code.get(r.code) else "", mapping_by_code.get(r.code).vas_label if mapping_by_code.get(r.code) else ""]
            for r in report.trial_balance.rows
        ]
        rows.append(["CONTROL", "TB_BALANCED", "Trial Balance balanced", "", report.controls["trial_balance_balanced"], "", ""])
        rows.append(["CONTROL", "BS_EQUATION", "Assets = Liabilities + Equity", "", report.controls["accounting_equation_balanced"], "", ""])
        rows.append(["CONTROL", "NET_INCOME", "Revenue - Expenses", "", report.income_statement.net_income, "", ""])
        rows.append(["CONTROL", "NET_CASH_FLOW", "Operating + Investing + Financing", "", report.cash_flow.net_cash_flow, "", ""])
        return _csv_response(f"vas-package-{from_date}-{to_date}.csv", rows)
    raise HTTPException(status_code=404, detail="Unsupported report_name")


# ── FISCAL PERIODS ────────────────────────────────────────────────────────────

@router.get(
    "/fiscal-periods",
    response_model=list[FiscalPeriod],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE))],
    summary="Danh sách fiscal periods",
)
async def list_fiscal_periods(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
):
    rows = conn.execute(
        """
        SELECT id, period_name, start_date, end_date, status,
               locked_by, locked_at, created_at
        FROM fiscal_periods
        ORDER BY start_date DESC
        """
    ).fetchall()
    return [
        FiscalPeriod(
            id=r[0], period_name=r[1], start_date=r[2], end_date=r[3],
            status=r[4], locked_by=r[5], locked_at=r[6], created_at=r[7],
        )
        for r in rows
    ]


@router.patch(
    "/fiscal-periods/{period_name}/lock",
    response_model=dict,
    dependencies=[Depends(require_role(Role.CFO, Role.CHIEF_ACCOUNTANT, Role.ADMIN))],
    summary="Lock fiscal period — chặn mọi journal entry trong kỳ",
)
async def lock_period(
    period_name: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        return lock_fiscal_period(conn, period_name, locked_by=current_user["sub"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/fiscal-periods/{period_name}/close",
    response_model=FiscalPeriodCloseResult,
    dependencies=[Depends(require_role(Role.CFO, Role.CHIEF_ACCOUNTANT, Role.ADMIN))],
    summary="Period closing: chạy checklist kế toán rồi lock kỳ",
)
async def close_period(
    period_name: str,
    payload: FiscalPeriodCloseRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        return close_fiscal_period(
            conn,
            period_name,
            closed_by=current_user["sub"],
            reason=payload.reason,
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.patch(
    "/fiscal-periods/{period_name}/unlock",
    response_model=dict,
    dependencies=[Depends(require_role(Role.CFO, Role.ADMIN))],
    summary="Unlock fiscal period (chỉ CFO/ADMIN, cần lý do)",
)
async def unlock_period(
    period_name: str,
    payload: FiscalPeriodUnlockRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        return unlock_fiscal_period(conn, period_name, unlocked_by=current_user["sub"], reason=payload.reason)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# ── BLACKLIST ─────────────────────────────────────────────────────────────────

@router.get(
    "/blacklist",
    response_model=list[BlacklistEntry],
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.CFO, Role.ADMIN))],
    summary="Danh sách blacklist entries",
)
async def list_blacklist(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    active_only: bool = Query(True),
    list_name: Optional[str] = Query(None),
    entry_type: Optional[str] = Query(None),
):
    conditions = []
    params = []
    if active_only:
        conditions.append("is_active = TRUE")
    if list_name:
        conditions.append("list_name = ?")
        params.append(list_name)
    if entry_type:
        conditions.append("entry_type = ?")
        params.append(entry_type)

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    rows = conn.execute(
        f"""
        SELECT id, entry_type, value, list_name, reason, severity,
               is_active, added_by, added_at, expires_at
        FROM blacklist_entries
        {where}
        ORDER BY added_at DESC
        """,
        params,
    ).fetchall()
    return [
        BlacklistEntry(
            id=r[0], entry_type=r[1], value=r[2], list_name=r[3],
            reason=r[4], severity=r[5], is_active=r[6],
            added_by=r[7], added_at=r[8], expires_at=r[9],
        )
        for r in rows
    ]


@router.post(
    "/blacklist",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.ADMIN))],
    summary="Khởi tạo yêu cầu thêm blacklist entry",
)
async def add_blacklist_entry(
    payload: BlacklistEntryCreate,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    request = governance_service.create_master_data_approval_request(
        conn,
        entity_type="BLACKLIST_ENTRY",
        action="CREATE",
        payload=payload.model_dump(mode="json"),
        requested_by=current_user["sub"],
        reason=payload.reason,
    )
    return {
        "status": "PENDING_APPROVAL",
        "request_id": request["id"],
        "entity_type": "BLACKLIST_ENTRY",
        "detail": "Blacklist entry queued for approval",
    }


@router.patch(
    "/blacklist/{entry_id}/deactivate",
    response_model=dict,
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.ADMIN))],
    summary="Khởi tạo yêu cầu vô hiệu hóa blacklist entry",
)
async def deactivate_blacklist_entry(
    entry_id: UUID,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
    reason: str = Query(..., min_length=5),
):
    row = conn.execute(
        "SELECT id, value, list_name FROM blacklist_entries WHERE id = ? AND is_active = TRUE",
        [str(entry_id)],
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy entry hoặc đã bị vô hiệu hóa")

    request = governance_service.create_master_data_approval_request(
        conn,
        entity_type="BLACKLIST_ENTRY",
        action="DEACTIVATE",
        payload={"id": str(entry_id)},
        requested_by=current_user["sub"],
        reason=reason,
    )
    return {
        "status": "PENDING_APPROVAL",
        "request_id": request["id"],
        "detail": f"Deactivation request submitted for entry {row[1]} ({row[2]})",
    }


# ── AUDIT TRAIL ───────────────────────────────────────────────────────────────

@router.get(
    "/audit-trail",
    response_model=list[AuditTrailRow],
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.CFO, Role.ADMIN, Role.CHIEF_ACCOUNTANT))],
    summary="Search immutable audit trail",
)
async def search_audit_trail(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    entity_type: Optional[str] = Query(None),
    entity_id: Optional[str] = Query(None),
    performed_by: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
):
    rows = audit_service.search_trail(
        conn,
        entity_type=entity_type,
        entity_id=entity_id,
        performed_by=performed_by,
        action=action,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
    )
    return [AuditTrailRow(**r) for r in rows]


@router.get(
    "/audit-trail/{entity_type}/{entity_id}",
    response_model=list[AuditTrailRow],
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.CFO, Role.ADMIN, Role.CHIEF_ACCOUNTANT))],
    summary="Xem audit trail của một entity",
)
async def get_audit_trail(
    entity_type: str,
    entity_id: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    limit: int = Query(100, ge=1, le=1000),
):
    rows = audit_service.get_trail(conn, entity_type, entity_id, limit=limit)
    return [AuditTrailRow(**r) for r in rows]


# ── FX RATES & REVALUATION ────────────────────────────────────────────────────

class FxRateUpsertRequest(BaseModel):
    rate_date: date
    from_currency: str = Field(..., min_length=3, max_length=10)
    to_currency: str = Field(default="VND", min_length=3, max_length=10)
    rate: Decimal = Field(..., gt=0)
    source: str = Field(default="MANUAL", description="SBV | ECB | MANUAL | BINANCE")


@router.get(
    "/fx-rates/current",
    response_model=dict,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
    summary="Lấy FX rate hiện tại cho một cặp currency",
)
async def get_current_fx_rate(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    from_currency: str = Query(...),
    to_currency: str = Query(default="VND"),
    as_of: Optional[date] = Query(None),
):
    rate = get_fx_rate(conn, from_currency=from_currency, to_currency=to_currency, as_of=as_of)
    if rate is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không có FX rate {from_currency}/{to_currency}",
        )
    return {"from_currency": from_currency, "to_currency": to_currency, "rate": float(rate), "as_of": str(as_of or "latest")}


@router.post(
    "/fx-rates",
    response_model=dict,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_role(Role.FINANCE, Role.ADMIN))],
    summary="Khởi tạo yêu cầu thêm/cập nhật FX rate",
)
async def upsert_rate(
    payload: FxRateUpsertRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    request = governance_service.create_master_data_approval_request(
        conn,
        entity_type="FX_RATE",
        action="UPDATE",
        payload=payload.model_dump(mode="json"),
        requested_by=current_user["sub"],
        reason=f"FX rate update request from {payload.source}",
    )
    return {
        "status": "PENDING_APPROVAL",
        "request_id": request["id"],
        "detail": f"FX rate {payload.from_currency}/{payload.to_currency} queued for approval",
    }


class FxRevaluationRequest(BaseModel):
    period_name: str = Field(..., description="VD: 2026-05")
    as_of_date: date


@router.post(
    "/fx-revaluation",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.CFO, Role.CHIEF_ACCOUNTANT, Role.ADMIN))],
    summary="Chạy FX revaluation cuối kỳ — tạo DRAFT journal entry unrealized PnL",
)
async def run_revaluation(
    payload: FxRevaluationRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        result = run_fx_revaluation(
            conn,
            period_name=payload.period_name,
            as_of_date=payload.as_of_date,
            created_by=current_user["sub"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return {
        "run_id": str(result.run_id),
        "period_name": result.period_name,
        "as_of_date": str(result.as_of_date),
        "total_gain_vnd": float(result.total_gain),
        "total_loss_vnd": float(result.total_loss),
        "net_pnl_vnd": float(result.net_pnl),
        "journal_entry_id": str(result.journal_entry_id) if result.journal_entry_id else None,
        "lines_count": len(result.lines),
        "skipped_reason": result.skipped_reason,
        "detail": "DRAFT journal entry đã được tạo. Cần approve trước khi POSTED." if result.journal_entry_id else result.skipped_reason,
    }
