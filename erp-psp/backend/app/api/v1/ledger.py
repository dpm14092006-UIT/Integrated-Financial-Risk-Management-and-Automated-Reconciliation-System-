from datetime import date
from decimal import Decimal
from typing import Annotated, Optional
from uuid import UUID

import duckdb
from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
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
    FiscalPeriodUnlockRequest,
    IncomeStatement,
    JournalApproveRequest,
    JournalEntry,
    JournalEntryCreate,
    JournalEntryDraftCreate,
    JournalRejectRequest,
    JournalReverseRequest,
    SubledgerReconciliation,
    TrialBalance,
)
from app.services import audit_service
from app.services.fx_service import get_fx_rate, run_fx_revaluation, upsert_fx_rate
from app.services.ledger_service import (
    approve_journal,
    create_draft,
    create_reversing_entry,
    get_account_statement,
    get_ap_gl_reconciliation,
    get_ar_gl_reconciliation,
    get_balance_sheet,
    get_cash_flow_statement,
    get_income_statement,
    get_trial_balance,
    lock_fiscal_period,
    post_journal_entry,
    publish_journal_posted_if_large,
    reject_journal,
    unlock_fiscal_period,
)

router = APIRouter(tags=["ledger"])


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
        reference=payload.reference,
        description=payload.description,
        created_by=current_user["sub"],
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
        entry = approve_journal(conn, entry_id, approved_by=current_user["sub"], reason=payload.reason)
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
               e.created_at
        FROM journal_entries e
        {where}
        ORDER BY e.entry_date DESC, e.created_at DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()

    result = []
    for r in rows:
        entry_id = r[0]
        lines_rows = conn.execute(
            """
            SELECT id, entry_id, account_id, debit, credit, currency, exchange_rate, memo
            FROM journal_lines WHERE entry_id = ?
            """,
            [str(entry_id)],
        ).fetchall()
        lines = [
            {
                "id": lr[0], "entry_id": lr[1], "account_id": lr[2],
                "debit": lr[3], "credit": lr[4], "currency": lr[5],
                "exchange_rate": lr[6], "memo": lr[7],
            }
            for lr in lines_rows
        ]
        result.append(JournalEntry(
            id=r[0], entry_date=r[1], reference=r[2], description=r[3],
            created_by=r[4], status=r[5], posting_date=r[6], fiscal_period_id=r[7],
            approved_by=r[8], approved_at=r[9], rejected_by=r[10],
            rejection_reason=r[11], approval_level_required=r[12],
            is_reversing=bool(r[13]), original_entry_id=r[14],
            created_at=r[15], lines=lines,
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
):
    return get_trial_balance(conn, as_of=as_of, currency=currency)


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
):
    return get_balance_sheet(conn, as_of=as_of, currency=currency)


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
):
    return get_income_statement(conn, from_date=from_date, to_date=to_date, currency=currency)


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
):
    return get_cash_flow_statement(conn, from_date=from_date, to_date=to_date, currency=currency)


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
    response_model=BlacklistEntry,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.ADMIN))],
    summary="Thêm entry vào blacklist",
)
async def add_blacklist_entry(
    payload: BlacklistEntryCreate,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    from uuid import uuid4
    from datetime import datetime, timezone

    entry_id = str(uuid4())
    now = datetime.now(timezone.utc)
    added_by = current_user["sub"]

    conn.execute(
        """
        INSERT INTO blacklist_entries
            (id, entry_type, value, list_name, reason, severity, is_active, added_by, added_at, expires_at)
        VALUES (?, ?, ?, ?, ?, ?, TRUE, ?, ?, ?)
        """,
        [
            entry_id, payload.entry_type, payload.value, payload.list_name,
            payload.reason, payload.severity, added_by, now, payload.expires_at,
        ],
    )

    audit_service.log(
        conn,
        entity_type="blacklist_entry",
        entity_id=entry_id,
        action="CREATE",
        performed_by=added_by,
        field_name="value",
        new_value=f"{payload.entry_type}:{payload.value} ({payload.list_name}/{payload.severity})",
        reason=payload.reason,
    )

    return BlacklistEntry(
        id=entry_id, entry_type=payload.entry_type, value=payload.value,
        list_name=payload.list_name, reason=payload.reason, severity=payload.severity,
        is_active=True, added_by=added_by, added_at=now, expires_at=payload.expires_at,
    )


@router.patch(
    "/blacklist/{entry_id}/deactivate",
    response_model=dict,
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.ADMIN))],
    summary="Vô hiệu hóa blacklist entry",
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

    conn.execute(
        "UPDATE blacklist_entries SET is_active = FALSE WHERE id = ?",
        [str(entry_id)],
    )

    audit_service.log(
        conn,
        entity_type="blacklist_entry",
        entity_id=str(entry_id),
        action="UPDATE",
        performed_by=current_user["sub"],
        field_name="is_active",
        old_value="TRUE",
        new_value="FALSE",
        reason=reason,
    )

    return {"detail": f"Entry {row[1]} ({row[2]}) đã được vô hiệu hóa"}


# ── AUDIT TRAIL ───────────────────────────────────────────────────────────────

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
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_role(Role.FINANCE, Role.ADMIN))],
    summary="Thêm/cập nhật FX rate",
)
async def upsert_rate(
    payload: FxRateUpsertRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    return upsert_fx_rate(
        conn,
        rate_date=payload.rate_date,
        from_currency=payload.from_currency,
        to_currency=payload.to_currency,
        rate=payload.rate,
        source=payload.source,
        updated_by=current_user["sub"],
    )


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
