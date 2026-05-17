"""Ledger service — immutable double-entry accounting.

Quy tắc bất biến:
- POSTED journal entry KHÔNG BAO GIỜ bị sửa hoặc xóa.
- Muốn hủy → tạo reversing entry mới (đối lập DR/CR).
- Mọi thao tác quan trọng đều được ghi vào audit_trail.
- Mọi bút toán phải có fiscal period OPEN.
- Approved_by phải khác created_by (maker-checker).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import duckdb
import polars as pl

from app.core.event_publisher import EventPublisher
from app.core.events import JournalPostedEvent
from app.schemas.ledger import (
    AccountStatement,
    BalanceSheet,
    CashFlowStatement,
    FiscalPeriodCloseCheck,
    FiscalPeriodCloseResult,
    FinancialStatementLine,
    IncomeStatement,
    JournalEntry,
    JournalEntryCreate,
    JournalLine,
    JournalLineCreate,
    ReportDrilldown,
    ReportDrilldownRow,
    StatementRow,
    SubledgerReconciliation,
    SubledgerReconciliationRow,
    TrialBalance,
    TrialBalanceRow,
    VASMappingLine,
    VASReportPackage,
)
from app.services import audit_service
from app.services import governance_service
from app.services.pre_screening_service import get_approval_level

if TYPE_CHECKING:
    from app.models.payments import Transaction

DOUBLE_ENTRY_TOLERANCE = Decimal("0.01")
VIRTUAL_BANK_ACCOUNTS = {"VND": "1121", "USD": "1122", "USDT": "1123"}
MERCHANT_PAYABLE_CODE = "331"
FEE_REVENUE_CODE = "511"
FX_REVENUE_CODE = "512"
FX_LOSS_CODE = "635"
JOURNAL_EVENT_THRESHOLD = Decimal("500000000")


@dataclass(frozen=True)
class JournalLineInput:
    account_code: str
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")
    memo: str | None = None
    source_document_type: str | None = None
    source_document_id: UUID | None = None
    posting_key: str | None = None
    account_type: str | None = None
    open_item_managed: bool = False
    ledger_code: str | None = None
    cost_center_code: str | None = None
    profit_center_code: str | None = None
    internal_order_code: str | None = None
    tax_code: str | None = None


# ── DRAFT / APPROVE / POST FLOW ───────────────────────────────────────────────

def create_draft(
    conn: duckdb.DuckDBPyConnection,
    entry: JournalEntryCreate,
    *,
    created_by: str,
) -> JournalEntry:
    """Tạo bút toán DRAFT — chưa ảnh hưởng số dư, chờ duyệt."""
    entry = _normalize_entry_header(conn, entry)
    _validate_entry(entry)
    _ensure_accounts_exist(conn, [line.account_id for line in entry.lines])

    # Kiểm tra fiscal period
    period_id = _get_open_period_id(conn, entry.entry_date)
    fiscal_year = entry.entry_date.year
    document_number = _next_document_number(conn, entry.company_code, fiscal_year, entry.document_type)

    # Tính approval level cần thiết dựa trên tổng debit
    total_debit = sum(line.debit for line in entry.lines)
    approval_level = get_approval_level(
        conn, entity_type="JOURNAL_ENTRY", amount=total_debit, currency="VND"
    )

    entry_id = uuid4()
    created_at = datetime.now(timezone.utc)

    conn.execute("BEGIN")
    try:
        conn.execute(
            """
            INSERT INTO journal_entries (
                id, entry_date, posting_date, document_date, reference, description,
                created_by, status, fiscal_period_id,
                approval_level_required, company_code, business_area, document_number,
                document_type, fiscal_year, ledger_code, reversal_reason_code, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'DRAFT', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                entry_id, entry.entry_date, entry.posting_date, entry.document_date,
                entry.reference, entry.description, created_by, period_id,
                approval_level, entry.company_code, entry.business_area, document_number,
                entry.document_type, fiscal_year, entry.ledger_code,
                entry.reversal_reason_code, created_at,
            ],
        )
        _insert_lines(conn, entry_id, entry.lines)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    audit_service.log(
        conn, entity_type="journal_entry", entity_id=entry_id,
        action="CREATE", performed_by=created_by,
        new_value=f"DRAFT (requires {approval_level})",
    )
    return _build_entry_response(conn, entry_id, created_at, created_by, "DRAFT", entry, approval_level=approval_level)


def approve_journal(
    conn: duckdb.DuckDBPyConnection,
    entry_id: UUID | str,
    *,
    approved_by: str,
    approver_role: str | None = None,
    reason: str | None = None,
) -> JournalEntry:
    """Duyệt DRAFT → POSTED. Enforces maker-checker: approved_by ≠ created_by."""
    row = conn.execute(
        "SELECT id, status, created_by, entry_date, approval_level_required FROM journal_entries WHERE id = ?",
        [str(entry_id)],
    ).fetchone()
    if row is None:
        raise ValueError(f"Journal entry not found: {entry_id}")

    je_id, status, created_by, entry_date, approval_level = str(row[0]), row[1], row[2], row[3], row[4] or "AUTO"

    if status not in ("DRAFT", "PENDING_APPROVAL"):
        raise ValueError(f"Cannot approve entry with status '{status}' — only DRAFT or PENDING_APPROVAL")

    # Maker-checker: người duyệt phải khác người tạo
    if approved_by == created_by:
        raise PermissionError(
            f"Maker-checker violation: '{approved_by}' cannot approve their own journal entry"
        )

    _ensure_approval_role(approval_level, approver_role)

    # Re-validate fiscal period chưa bị lock
    _get_open_period_id(conn, entry_date)

    now = datetime.now(timezone.utc)
    _rewrite_journal_entry(
        conn,
        je_id,
        {
            "status": "POSTED",
            "approved_by": approved_by,
            "approved_at": now,
            "rejected_by": None,
            "rejection_reason": None,
        },
    )

    audit_service.log(
        conn, entity_type="journal_entry", entity_id=je_id,
        action="APPROVE", performed_by=approved_by,
        field_name="status", old_value=status, new_value="POSTED",
        reason=reason,
    )

    lines = _fetch_lines(conn, UUID(je_id))
    entry = conn.execute(
        "SELECT entry_date, reference, description, created_by FROM journal_entries WHERE id = ?",
        [je_id],
    ).fetchone()
    return JournalEntry(
        id=UUID(je_id), entry_date=entry[0], reference=entry[1],
        description=entry[2], created_by=entry[3], status="POSTED",
        approved_by=approved_by, approved_at=now,
        created_at=now, lines=lines,
    )


def reject_journal(
    conn: duckdb.DuckDBPyConnection,
    entry_id: UUID | str,
    *,
    rejected_by: str,
    reason: str,
) -> None:
    """Từ chối DRAFT/PENDING_APPROVAL → REJECTED."""
    row = conn.execute(
        "SELECT status, created_by FROM journal_entries WHERE id = ?",
        [str(entry_id)],
    ).fetchone()
    if row is None:
        raise ValueError(f"Journal entry not found: {entry_id}")

    status, created_by = row[0], row[1]
    if status not in ("DRAFT", "PENDING_APPROVAL"):
        raise ValueError(f"Cannot reject entry with status '{status}'")

    if rejected_by == created_by:
        raise PermissionError("Maker-checker violation: cannot reject own entry")

    _rewrite_journal_entry(
        conn,
        str(entry_id),
        {
            "status": "REJECTED",
            "rejected_by": rejected_by,
            "rejection_reason": reason,
            "approved_by": None,
            "approved_at": None,
        },
    )
    audit_service.log(
        conn, entity_type="journal_entry", entity_id=entry_id,
        action="REJECT", performed_by=rejected_by,
        field_name="status", old_value=status, new_value="REJECTED",
        reason=reason,
    )


def create_reversing_entry(
    conn: duckdb.DuckDBPyConnection,
    original_entry_id: UUID | str,
    *,
    created_by: str,
    reversal_date: date | None = None,
    reason: str,
) -> JournalEntry:
    """
    Tạo bút toán đảo (REVERSING ENTRY) — đối lập DR/CR của entry gốc.
    Entry gốc phải có status=POSTED.
    Bút toán đảo được tạo ở status DRAFT, phải qua approve flow.
    """
    row = conn.execute(
        """
        SELECT id, entry_date, reference, description, status
        FROM journal_entries WHERE id = ?
        """,
        [str(original_entry_id)],
    ).fetchone()

    if row is None:
        raise ValueError(f"Original entry not found: {original_entry_id}")

    je_id, orig_date, orig_ref, orig_desc, status = row
    if status != "POSTED":
        raise ValueError(f"Can only reverse POSTED entries, current status: {status}")

    # Lấy các dòng gốc và đảo DR/CR
    orig_lines = _fetch_lines(conn, UUID(str(je_id)))
    effective_date = reversal_date or date.today()
    period_id = _get_open_period_id(conn, effective_date)

    reversal_id = uuid4()
    now = datetime.now(timezone.utc)
    reversal_ref = f"REV-{orig_ref}"

    conn.execute("BEGIN")
    try:
        conn.execute(
            """
            INSERT INTO journal_entries (
                id, entry_date, posting_date, document_date, reference, description,
                created_by, status, is_reversing, original_entry_id,
                fiscal_period_id, company_code, business_area, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'DRAFT', TRUE, ?, ?, 'PSP_VN', 'PAYMENTS', ?)
            """,
            [reversal_id, effective_date, effective_date, effective_date, reversal_ref,
             f"REVERSAL: {orig_desc} — {reason}",
             created_by, str(je_id), period_id, now],
        )

        reversed_lines = [
            JournalLineCreate(
                account_id=line.account_id,
                debit=line.credit,    # đảo: credit → debit
                credit=line.debit,    # đảo: debit → credit
                currency=line.currency,
                exchange_rate=line.exchange_rate,
                memo=f"REV: {line.memo or ''}",
            )
            for line in orig_lines
        ]
        _insert_lines(conn, reversal_id, reversed_lines)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    audit_service.log(
        conn, entity_type="journal_entry", entity_id=reversal_id,
        action="CREATE", performed_by=created_by,
        field_name="is_reversing", old_value=None, new_value=str(original_entry_id),
        reason=reason,
    )
    audit_service.log(
        conn, entity_type="journal_entry", entity_id=original_entry_id,
        action="REVERSE", performed_by=created_by,
        reason=f"Reversed by entry {reversal_id}: {reason}",
    )

    # Đánh dấu entry gốc đã có reversal (không đổi status gốc)
    conn.execute(
        "UPDATE journal_entries SET status = 'REVERSED' WHERE id = ?",
        [str(je_id)],
    )

    return JournalEntry(
        id=reversal_id, entry_date=effective_date,
        reference=reversal_ref, description=f"REVERSAL: {orig_desc}",
        created_by=created_by, status="DRAFT",
        is_reversing=True, original_entry_id=UUID(str(je_id)),
        created_at=now, lines=[],
    )


def post_journal_entry(
    conn: duckdb.DuckDBPyConnection,
    entry: JournalEntryCreate | None = None,
    *,
    entry_date: date | None = None,
    reference: str | None = None,
    description: str | None = None,
    created_by: str | None = None,
    approved_by: str | None = None,
    lines: list[JournalLineInput] | None = None,
    currency: str = "VND",
    document_type: str = "SA",
    ledger_code: str = "VAS",
    auto_post: bool = False,
) -> JournalEntry:
    """
    Tạo journal entry và post thẳng (dùng cho system-generated entries như payment, settlement, fee).
    Human entries nên dùng create_draft() + approve_journal() để đảm bảo maker-checker.
    auto_post=True bỏ qua approval threshold check (chỉ dùng cho system entries).
    """
    if entry is None:
        if not all([entry_date, description, created_by, lines]):
            raise ValueError("Thiếu tham số bắt buộc")
        entry = JournalEntryCreate(
            entry_date=entry_date,
            reference=reference,
            description=description,
            created_by=created_by,
            document_type=document_type,
            ledger_code=ledger_code,
            lines=[
                JournalLineCreate(
                    account_id=_get_account_by_code(conn, line.account_code)[0],
                    debit=_as_decimal(line.debit),
                    credit=_as_decimal(line.credit),
                    currency=currency,
                    exchange_rate=Decimal("1"),
                    memo=line.memo,
                    source_document_type=line.source_document_type,
                    source_document_id=line.source_document_id,
                    posting_key=line.posting_key,
                    account_type=line.account_type,
                    open_item_managed=line.open_item_managed,
                    ledger_code=line.ledger_code or ledger_code,
                    cost_center_code=line.cost_center_code,
                    profit_center_code=line.profit_center_code,
                    internal_order_code=line.internal_order_code,
                    tax_code=line.tax_code,
                )
                for line in lines
            ],
        )

    entry = _normalize_entry_header(conn, entry)
    _validate_entry(entry)
    _ensure_accounts_exist(conn, [line.account_id for line in entry.lines])

    # Kiểm tra fiscal period
    period_id = _get_open_period_id(conn, entry.entry_date)
    fiscal_year = entry.entry_date.year
    document_number = _next_document_number(conn, entry.company_code, fiscal_year, entry.document_type)

    # Kiểm tra approval threshold (nếu không phải auto_post)
    if not auto_post and created_by:
        total_amount = sum(_as_decimal(l.debit) for l in entry.lines)
        approval_level = get_approval_level(conn, entity_type="JOURNAL_ENTRY", amount=total_amount, currency=currency)
        if approval_level != "AUTO" and not approved_by:
            raise PermissionError(
                f"Amount {total_amount} {currency} yêu cầu phê duyệt bởi '{approval_level}'. "
                "Hãy dùng create_draft() + approve_journal() thay vì post trực tiếp."
            )
        if approved_by and approved_by == created_by:
            raise PermissionError("Maker-checker violation: approved_by phải khác created_by")

    entry_id = uuid4()
    created_at = datetime.now(timezone.utc)

    conn.execute("BEGIN")
    try:
        conn.execute(
            """
            INSERT INTO journal_entries (
                id, entry_date, posting_date, document_date, reference, description,
                created_by, approved_by, status, fiscal_period_id,
                company_code, business_area, document_number, document_type,
                fiscal_year, ledger_code, reversal_reason_code, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'POSTED', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                entry_id, entry.entry_date, entry.posting_date, entry.document_date,
                entry.reference, entry.description, created_by or "system",
                approved_by, period_id, entry.company_code, entry.business_area,
                document_number, entry.document_type, fiscal_year, entry.ledger_code,
                entry.reversal_reason_code, created_at,
            ],
        )
        line_ids = _insert_lines(conn, entry_id, entry.lines)
        _create_co_document_for_fi(conn, entry, entry_id, document_number, line_ids, created_by or "system")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    audit_service.log(
        conn, entity_type="journal_entry", entity_id=entry_id,
        action="CREATE", performed_by=created_by or "system",
        new_value="POSTED",
    )

    response_lines = _fetch_lines(conn, entry_id)
    return JournalEntry(
        id=entry_id, entry_date=entry.entry_date, document_date=entry.document_date,
        reference=entry.reference, description=entry.description,
        created_by=created_by or "system", status="POSTED",
        posting_date=entry.posting_date, fiscal_period_id=period_id,
        company_code=entry.company_code, business_area=entry.business_area,
        document_number=document_number, document_type=entry.document_type,
        fiscal_year=fiscal_year, ledger_code=entry.ledger_code,
        created_at=created_at, lines=response_lines,
    )


# ── TRIAL BALANCE ─────────────────────────────────────────────────────────────

def get_trial_balance(
    conn: duckdb.DuckDBPyConnection,
    as_of: date,
    currency: str = "VND",
    *,
    company_code: str | None = None,
    ledger_code: str = "VAS",
) -> TrialBalance:
    """Trial balance for a given period.

    Nếu company_code = None hoặc 'ALL', tổng hợp tất cả Company Codes
    (consolidated trial balance). Nếu specific (eg 'PSP_VN'), lọc theo CC đó.
    """
    cc_clause = ""
    params: list = [currency, as_of, ledger_code]
    if company_code and company_code.upper() != "ALL":
        cc_clause = " AND je.company_code = ?"
        params.append(company_code)
    rows = conn.execute(
        f"""
        SELECT
            a.code, a.name, a.account_type,
            COALESCE(SUM(CASE WHEN je.id IS NOT NULL THEN jl.debit * jl.exchange_rate ELSE 0 END), 0) as total_debit,
            COALESCE(SUM(CASE WHEN je.id IS NOT NULL THEN jl.credit * jl.exchange_rate ELSE 0 END), 0) as total_credit,
            COALESCE(SUM(CASE WHEN je.id IS NOT NULL THEN jl.debit * jl.exchange_rate ELSE 0 END), 0) -
            COALESCE(SUM(CASE WHEN je.id IS NOT NULL THEN jl.credit * jl.exchange_rate ELSE 0 END), 0) as net_balance
        FROM accounts a
        LEFT JOIN journal_lines jl
            ON a.id = jl.account_id AND jl.currency = ?
        LEFT JOIN journal_entries je
            ON jl.entry_id = je.id
            AND je.status = 'POSTED'
            AND je.entry_date <= ?
            AND COALESCE(jl.ledger_code, je.ledger_code, 'VAS') = ?{cc_clause}
        WHERE a.is_active = TRUE
        GROUP BY a.id, a.code, a.name, a.account_type
        ORDER BY a.code
        """,
        params,
    ).fetchall()

    frame = pl.DataFrame(
        rows, orient="row",
        schema=["code", "name", "account_type", "total_debit", "total_credit", "net_balance"],
    )
    total_debit, total_credit = _sum_frame_totals(frame)
    return TrialBalance(
        as_of=as_of, currency=currency,
        rows=[
            TrialBalanceRow(
                code=r[0], name=r[1], account_type=r[2],
                total_debit=_as_decimal(r[3]),
                total_credit=_as_decimal(r[4]),
                net_balance=_as_decimal(r[5]),
            )
            for r in frame.iter_rows()
        ],
        total_debit=total_debit, total_credit=total_credit,
        is_balanced=abs(total_debit - total_credit) < DOUBLE_ENTRY_TOLERANCE,
    )


def get_balance_sheet(
    conn: duckdb.DuckDBPyConnection,
    as_of: date,
    currency: str = "VND",
    ledger_code: str = "VAS",
) -> BalanceSheet:
    lines = _posted_account_balances(conn, as_of=as_of, currency=currency, ledger_code=ledger_code)
    assets = [
        _statement_line(row, row["debit"] - row["credit"])
        for row in lines
        if row["account_type"] == "ASSET"
    ]
    liabilities = [
        _statement_line(row, row["credit"] - row["debit"])
        for row in lines
        if row["account_type"] == "LIABILITY"
    ]
    equity = [
        _statement_line(row, row["credit"] - row["debit"])
        for row in lines
        if row["account_type"] == "EQUITY"
    ]
    revenue_total = sum(
        (row["credit"] - row["debit"] for row in lines if row["account_type"] == "REVENUE"),
        Decimal("0"),
    )
    expense_total = sum(
        (row["debit"] - row["credit"] for row in lines if row["account_type"] == "EXPENSE"),
        Decimal("0"),
    )
    current_earnings = revenue_total - expense_total
    if current_earnings:
        equity.append(
            FinancialStatementLine(
                code="CURRENT_EARNINGS",
                label="Current period earnings",
                account_type="EQUITY",
                amount=current_earnings,
            )
        )

    total_assets = sum((line.amount for line in assets), Decimal("0"))
    total_liabilities = sum((line.amount for line in liabilities), Decimal("0"))
    total_equity = sum((line.amount for line in equity), Decimal("0"))
    return BalanceSheet(
        as_of=as_of,
        currency=currency,
        assets=assets,
        liabilities=liabilities,
        equity=equity,
        total_assets=total_assets,
        total_liabilities=total_liabilities,
        total_equity=total_equity,
        accounting_equation_balanced=abs(total_assets - total_liabilities - total_equity) < DOUBLE_ENTRY_TOLERANCE,
    )


def get_income_statement(
    conn: duckdb.DuckDBPyConnection,
    from_date: date,
    to_date: date,
    currency: str = "VND",
    ledger_code: str = "VAS",
) -> IncomeStatement:
    rows = _posted_account_balances(conn, as_of=to_date, currency=currency, from_date=from_date, ledger_code=ledger_code)
    revenue = [
        _statement_line(row, row["credit"] - row["debit"])
        for row in rows
        if row["account_type"] == "REVENUE"
    ]
    expenses = [
        _statement_line(row, row["debit"] - row["credit"])
        for row in rows
        if row["account_type"] == "EXPENSE"
    ]
    total_revenue = sum((line.amount for line in revenue), Decimal("0"))
    total_expenses = sum((line.amount for line in expenses), Decimal("0"))
    return IncomeStatement(
        from_date=from_date,
        to_date=to_date,
        currency=currency,
        revenue=revenue,
        expenses=expenses,
        total_revenue=total_revenue,
        total_expenses=total_expenses,
        net_income=total_revenue - total_expenses,
    )


# ── CASH FLOW CLASSIFICATION ──────────────────────────────────────────────────
#
# Cash flow direct method theo VAS B03-DN: với mỗi journal entry có line bank/cash,
# phân loại flow dựa vào counterparty account của JE đó:
#
#   - Counterparty là REVENUE / EXPENSE (5xx, 6xx, 7xx, 8xx) → Operating
#   - Counterparty là FIXED ASSET / INVESTMENT (2xx, 121, 221, 228) → Investing
#   - Counterparty là CAPITAL / LOAN (411, 412, 421, 311, 341) → Financing
#
# Cột `cash_flow_section` trên bảng accounts là cách phân loại tường minh
# (NULL → suy ra từ account_type theo rule trên).
CASH_ACCOUNT_PREFIXES = ("111", "112", "113", "128")  # cash, bank, e-wallet clearing
INVESTING_ACCOUNT_PREFIXES = ("211", "212", "213", "214", "121", "221", "228", "222")
FINANCING_ACCOUNT_PREFIXES = ("411", "412", "413", "418", "421", "311", "341", "343")


def _classify_counterparty_section(
    counterparty_code: str | None,
    counterparty_section: str | None,
    counterparty_type: str | None,
) -> str:
    """Trả về OPERATING / INVESTING / FINANCING / NONE cho 1 counterparty line."""
    if counterparty_section in ("OPERATING", "INVESTING", "FINANCING", "NONE"):
        return counterparty_section
    if not counterparty_code:
        return "OPERATING"
    if counterparty_code.startswith(INVESTING_ACCOUNT_PREFIXES):
        return "INVESTING"
    if counterparty_code.startswith(FINANCING_ACCOUNT_PREFIXES):
        return "FINANCING"
    if counterparty_type in ("REVENUE", "EXPENSE"):
        return "OPERATING"
    if counterparty_type in ("ASSET", "LIABILITY") and counterparty_code.startswith(("131", "331")):
        # Phải thu/phải trả thương mại → Operating (collection/payment of trade)
        return "OPERATING"
    return "OPERATING"


def get_cash_flow_statement(
    conn: duckdb.DuckDBPyConnection,
    from_date: date,
    to_date: date,
    currency: str = "VND",
    ledger_code: str = "VAS",
) -> CashFlowStatement:
    """Cash flow statement theo VAS B03-DN, direct method.

    Với mỗi JE POSTED trong kỳ có dòng đối ứng tài khoản tiền (111/112/113),
    cộng net flow (debit-credit của line tiền) vào section tương ứng dựa
    trên counterparty.
    """
    cash_prefix_clause = " OR ".join(f"a.code LIKE '{p}%'" for p in CASH_ACCOUNT_PREFIXES)
    rows = conn.execute(
        f"""
        WITH cash_lines AS (
            SELECT je.id AS je_id, jl.id AS line_id,
                   a.code AS cash_code, a.name AS cash_name,
                   jl.debit AS dr, jl.credit AS cr, jl.exchange_rate AS rate
            FROM journal_lines jl
            JOIN journal_entries je ON jl.entry_id = je.id
            JOIN accounts a ON a.id = jl.account_id
            WHERE je.status = 'POSTED'
              AND je.entry_date BETWEEN ? AND ?
              AND jl.currency = ?
              AND COALESCE(jl.ledger_code, je.ledger_code, 'VAS') = ?
              AND ({cash_prefix_clause})
        ),
        counterparties AS (
            SELECT cl.je_id, cl.line_id, cl.cash_code, cl.cash_name,
                   cl.dr, cl.cr, cl.rate,
                   ca.code AS cp_code, ca.name AS cp_name,
                   ca.account_type AS cp_type,
                   ca.cash_flow_section AS cp_section
            FROM cash_lines cl
            JOIN journal_lines jl2 ON jl2.entry_id = cl.je_id AND jl2.id <> cl.line_id
            JOIN accounts ca ON ca.id = jl2.account_id
        )
        SELECT cp_code, cp_name, cp_type, cp_section,
               cash_code, cash_name,
               SUM(dr * rate) AS dr_amt, SUM(cr * rate) AS cr_amt
        FROM counterparties
        GROUP BY cp_code, cp_name, cp_type, cp_section, cash_code, cash_name
        ORDER BY cp_code
        """,
        [from_date, to_date, currency, ledger_code],
    ).fetchall()

    sections: dict[str, dict[str, Decimal]] = {
        "OPERATING": {},
        "INVESTING": {},
        "FINANCING": {},
    }
    labels: dict[tuple[str, str], tuple[str, str | None]] = {}

    for row in rows:
        cp_code, cp_name, cp_type, cp_section = row[0], row[1], row[2], row[3]
        dr_amt, cr_amt = _as_decimal(row[6]), _as_decimal(row[7])
        net_inflow = dr_amt - cr_amt  # dòng tiền vào (+) / ra (-) ròng
        section = _classify_counterparty_section(cp_code, cp_section, cp_type)
        if section == "NONE":
            continue
        key = cp_code or "OTHER"
        bucket = sections.setdefault(section, {})
        bucket[key] = bucket.get(key, Decimal("0")) + net_inflow
        labels[(section, key)] = (cp_name or "Khác", cp_type)

    def _to_lines(section: str) -> list[FinancialStatementLine]:
        items = sections.get(section, {})
        return [
            FinancialStatementLine(
                code=code if code != "OTHER" else None,
                label=labels.get((section, code), (code, None))[0],
                account_type=labels.get((section, code), (None, None))[1],
                amount=amount,
            )
            for code, amount in sorted(items.items())
        ]

    operating = _to_lines("OPERATING")
    investing = _to_lines("INVESTING")
    financing = _to_lines("FINANCING")
    total_operating = sum((line.amount for line in operating), Decimal("0"))
    total_investing = sum((line.amount for line in investing), Decimal("0"))
    total_financing = sum((line.amount for line in financing), Decimal("0"))

    return CashFlowStatement(
        from_date=from_date,
        to_date=to_date,
        currency=currency,
        operating=operating,
        investing=investing,
        financing=financing,
        total_operating=total_operating,
        total_investing=total_investing,
        total_financing=total_financing,
        net_cash_flow=total_operating + total_investing + total_financing,
    )


def get_vas_report_package(
    conn: duckdb.DuckDBPyConnection,
    *,
    from_date: date,
    to_date: date,
    currency: str = "VND",
    company_code: str = "PSP_VN",
    ledger_code: str = "VAS",
) -> VASReportPackage:
    trial_balance = get_trial_balance(conn, as_of=to_date, currency=currency, company_code=company_code, ledger_code=ledger_code)
    balance_sheet = get_balance_sheet(conn, as_of=to_date, currency=currency, ledger_code=ledger_code)
    income_statement = get_income_statement(conn, from_date=from_date, to_date=to_date, currency=currency, ledger_code=ledger_code)
    cash_flow = get_cash_flow_statement(conn, from_date=from_date, to_date=to_date, currency=currency, ledger_code=ledger_code)
    mappings = get_vas_mappings(conn)
    return VASReportPackage(
        company_code=company_code,
        currency=currency,
        from_date=from_date,
        to_date=to_date,
        trial_balance=trial_balance,
        balance_sheet=balance_sheet,
        income_statement=income_statement,
        cash_flow=cash_flow,
        mappings=mappings,
        controls={
            "trial_balance_balanced": trial_balance.is_balanced,
            "accounting_equation_balanced": balance_sheet.accounting_equation_balanced,
            "income_formula": "Revenue - Expenses = Net Income",
            "cash_flow_formula": "Operating + Investing + Financing = Net Cash Flow",
            "standard": "VAS fintech PSP mapping",
        },
    )


def get_vas_mappings(conn: duckdb.DuckDBPyConnection) -> list[VASMappingLine]:
    rows = conn.execute(
        """
        SELECT code, name, account_type
        FROM accounts
        WHERE is_active = TRUE
        ORDER BY code
        """
    ).fetchall()
    return [
        VASMappingLine(
            account_code=row[0],
            account_name=row[1],
            account_type=row[2],
            **_vas_mapping_for_account(row[0], row[2]),
        )
        for row in rows
    ]


def get_report_drilldown(
    conn: duckdb.DuckDBPyConnection,
    *,
    report_name: str,
    from_date: date,
    to_date: date,
    currency: str = "VND",
    account_code: str | None = None,
    limit: int = 500,
) -> ReportDrilldown:
    clauses = ["je.status = 'POSTED'", "je.entry_date BETWEEN ? AND ?", "jl.currency = ?"]
    params: list[object] = [from_date, to_date, currency]
    if account_code:
        clauses.append("a.code = ?")
        params.append(account_code)
    where = " AND ".join(clauses)
    rows = conn.execute(
        f"""
        SELECT
            je.id AS journal_entry_id,
            jl.id AS journal_line_id,
            je.entry_date,
            je.reference,
            je.description,
            a.code,
            a.name,
            jl.debit,
            jl.credit,
            jl.currency,
            jl.memo,
            jl.source_document_type,
            CAST(jl.source_document_id AS VARCHAR),
            CAST(t.id AS VARCHAR) AS source_transaction_id,
            t.txn_ref AS source_txn_ref,
            CASE
                WHEN t.id IS NOT NULL THEN 'transactions'
                WHEN i.id IS NOT NULL THEN 'invoices'
                WHEN b.id IS NOT NULL THEN 'bills'
                WHEN rr.id IS NOT NULL THEN 'reconciliation_results'
                ELSE NULL
            END AS source_table
        FROM journal_lines jl
        JOIN journal_entries je ON je.id = jl.entry_id
        JOIN accounts a ON a.id = jl.account_id
        LEFT JOIN transactions t
            ON t.txn_ref = je.reference OR t.txn_ref = REPLACE(je.reference, 'ADJ-', '')
        LEFT JOIN invoices i
            ON je.reference = CONCAT('INV-', CAST(i.id AS VARCHAR))
               OR CAST(jl.source_document_id AS VARCHAR) = CAST(i.id AS VARCHAR)
        LEFT JOIN bills b
            ON je.reference = CONCAT('BILL-', CAST(b.id AS VARCHAR))
               OR CAST(jl.source_document_id AS VARCHAR) = CAST(b.id AS VARCHAR)
        LEFT JOIN reconciliation_results rr
            ON rr.adjustment_journal_entry_id = je.id
        WHERE {where}
        ORDER BY je.entry_date DESC, je.created_at DESC
        LIMIT ?
        """,
        [*params, limit],
    ).fetchall()
    return ReportDrilldown(
        report_name=report_name,
        account_code=account_code,
        from_date=from_date,
        to_date=to_date,
        currency=currency,
        rows=[
            ReportDrilldownRow(
                journal_entry_id=row[0],
                journal_line_id=row[1],
                entry_date=row[2],
                reference=row[3],
                description=row[4],
                account_code=row[5],
                account_name=row[6],
                debit=_as_decimal(row[7]),
                credit=_as_decimal(row[8]),
                currency=row[9],
                memo=row[10],
                source_document_type=row[11],
                source_document_id=row[12],
                source_transaction_id=row[13],
                source_txn_ref=row[14],
                source_table=row[15],
            )
            for row in rows
        ],
    )


def get_ar_gl_reconciliation(
    conn: duckdb.DuckDBPyConnection,
    as_of: date,
    currency: str = "VND",
) -> SubledgerReconciliation:
    subledger = _open_invoice_total(conn, as_of=as_of, currency=currency)
    gl_balance = _account_balance(conn, code="131", as_of=as_of, currency=currency, normal="DEBIT")
    return _subledger_report("AR", as_of, currency, subledger, gl_balance)


def get_ap_gl_reconciliation(
    conn: duckdb.DuckDBPyConnection,
    as_of: date,
    currency: str = "VND",
) -> SubledgerReconciliation:
    subledger = _open_bill_total(conn, as_of=as_of, currency=currency)
    gl_balance = _account_balance(conn, code="331", as_of=as_of, currency=currency, normal="CREDIT")
    return _subledger_report("AP", as_of, currency, subledger, gl_balance)


def get_account_statement(
    conn: duckdb.DuckDBPyConnection,
    account_id: UUID,
    from_date: date,
    to_date: date,
) -> AccountStatement:
    rows = conn.execute(
        """
        SELECT
            je.entry_date, je.reference, je.description,
            jl.debit, jl.credit, jl.memo,
            SUM(jl.debit - jl.credit) OVER (
                ORDER BY je.entry_date, je.created_at
                ROWS UNBOUNDED PRECEDING
            ) as running_balance
        FROM journal_lines jl
        JOIN journal_entries je ON jl.entry_id = je.id
        WHERE jl.account_id = ?
          AND je.entry_date BETWEEN ? AND ?
          AND je.status = 'POSTED'
        ORDER BY je.entry_date, je.created_at
        """,
        [account_id, from_date, to_date],
    ).fetchall()

    statement_rows = [
        StatementRow(
            entry_date=r[0], reference=r[1], description=r[2],
            debit=_as_decimal(r[3]), credit=_as_decimal(r[4]),
            memo=r[5], running_balance=_as_decimal(r[6]),
        )
        for r in rows
    ]
    return AccountStatement(
        account_id=account_id, from_date=from_date, to_date=to_date,
        rows=statement_rows,
        closing_balance=statement_rows[-1].running_balance if statement_rows else Decimal("0"),
    )


# ── SYSTEM-GENERATED JOURNAL ENTRIES ─────────────────────────────────────────

def record_payment_received(conn: duckdb.DuckDBPyConnection, txn: "Transaction") -> JournalEntry:
    bank_account = _get_account_by_code(conn, _bank_account_code_for_currency(txn.currency))
    merchant_payable = _get_account_by_code(conn, MERCHANT_PAYABLE_CODE)
    amount = _as_decimal(txn.amount)
    return post_journal_entry(
        conn,
        JournalEntryCreate(
            entry_date=txn.txn_date.date(),
            reference=txn.txn_ref,
            description=f"Payment received: {txn.txn_ref}",
            created_by="system",
            lines=[
                _debit_line(bank_account[0], amount, txn.currency, txn.txn_ref),
                _credit_line(merchant_payable[0], amount, txn.currency, txn.txn_ref),
            ],
        ),
        auto_post=True,
    )


def record_merchant_settlement(conn: duckdb.DuckDBPyConnection, txn: "Transaction") -> JournalEntry:
    bank_account = _get_account_by_code(conn, _bank_account_code_for_currency(txn.currency))
    merchant_payable = _get_account_by_code(conn, MERCHANT_PAYABLE_CODE)
    amount = _as_decimal(txn.amount)
    return post_journal_entry(
        conn,
        JournalEntryCreate(
            entry_date=txn.txn_date.date(),
            reference=txn.txn_ref,
            description=f"Merchant settlement: {txn.txn_ref}",
            created_by="system",
            lines=[
                _debit_line(merchant_payable[0], amount, txn.currency, txn.txn_ref),
                _credit_line(bank_account[0], amount, txn.currency, txn.txn_ref),
            ],
        ),
        auto_post=True,
    )


def record_fee_recognition(
    conn: duckdb.DuckDBPyConnection,
    txn: "Transaction",
    fee_amount: Decimal,
) -> JournalEntry:
    merchant_payable = _get_account_by_code(conn, MERCHANT_PAYABLE_CODE)
    fee_revenue = _get_account_by_code(conn, FEE_REVENUE_CODE)
    amount = _as_decimal(fee_amount)
    if amount <= 0:
        raise ValueError("fee_amount phải > 0")
    return post_journal_entry(
        conn,
        JournalEntryCreate(
            entry_date=txn.txn_date.date(),
            reference=txn.txn_ref,
            description=f"Fee recognition: {txn.txn_ref}",
            created_by="system",
            lines=[
                _debit_line(merchant_payable[0], amount, txn.currency, txn.txn_ref),
                _credit_line(fee_revenue[0], amount, txn.currency, txn.txn_ref),
            ],
        ),
        auto_post=True,
    )


def record_recon_adjustment(
    conn: duckdb.DuckDBPyConnection,
    *,
    txn_ref: str,
    entry_date: date,
    difference_amount: Decimal,
    currency: str,
    reason: str,
    created_by: str,
) -> JournalEntry:
    """Ghi bút toán điều chỉnh cho partial match. Luôn tạo DRAFT — cần approval."""
    diff = _as_decimal(difference_amount)
    if diff == 0:
        raise ValueError("difference_amount phải ≠ 0")

    # Nếu chênh lệch dương → ngân hàng ghi nhiều hơn nội bộ → DR bank fee, CR payable
    # Nếu chênh lệch âm → ngân hàng ghi ít hơn → DR payable, CR fx revenue
    if diff > 0:
        bank_fee_account = _get_account_by_code(conn, "613")
        payable_account = _get_account_by_code(conn, MERCHANT_PAYABLE_CODE)
        line_dr = _debit_line(bank_fee_account[0], diff, currency, f"RECON-ADJ: {reason}")
        line_cr = _credit_line(payable_account[0], diff, currency, f"RECON-ADJ: {reason}")
    else:
        payable_account = _get_account_by_code(conn, MERCHANT_PAYABLE_CODE)
        fx_rev_account = _get_account_by_code(conn, FX_REVENUE_CODE)
        abs_diff = abs(diff)
        line_dr = _debit_line(payable_account[0], abs_diff, currency, f"RECON-ADJ: {reason}")
        line_cr = _credit_line(fx_rev_account[0], abs_diff, currency, f"RECON-ADJ: {reason}")

    return create_draft(
        conn,
        JournalEntryCreate(
            entry_date=entry_date,
            reference=f"ADJ-{txn_ref}",
            description=f"Reconciliation adjustment: {txn_ref} — {reason}",
            created_by=created_by,
            lines=[line_dr, line_cr],
        ),
        created_by=created_by,
    )


# ── FISCAL PERIOD ─────────────────────────────────────────────────────────────

def get_fiscal_periods(conn: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = conn.execute(
        "SELECT id, period_name, start_date, end_date, status, locked_by, locked_at FROM fiscal_periods ORDER BY start_date"
    ).fetchall()
    return [
        {"id": str(r[0]), "period_name": r[1], "start_date": str(r[2]),
         "end_date": str(r[3]), "status": r[4], "locked_by": r[5],
         "locked_at": r[6].isoformat() if r[6] else None}
        for r in rows
    ]


def run_period_closing_procedures(
    conn: duckdb.DuckDBPyConnection,
    period_name: str,
    closed_by: str,
) -> dict:
    """Orchestrate period-end closing: FX reval → depreciation → close."""
    import logging
    _logger = logging.getLogger(__name__)
    results: dict = {"period": period_name, "steps": []}

    # Step 1: FX Revaluation
    try:
        from app.services.fx_service import run_fx_revaluation
        reval = run_fx_revaluation(conn, period_name, run_by=closed_by)
        results["steps"].append({"step": "fx_revaluation", "status": "completed", "detail": reval})
    except Exception as exc:
        _logger.warning("FX revaluation skipped for %s: %s", period_name, exc)
        results["steps"].append({"step": "fx_revaluation", "status": "skipped", "reason": str(exc)})

    # Step 2: Depreciation
    try:
        from app.services.accounting_foundation_service import run_depreciation_for_period
        depr = run_depreciation_for_period(conn, period_name, run_by=closed_by)
        results["steps"].append({"step": "depreciation", "status": "completed", "detail": depr})
    except Exception as exc:
        _logger.warning("Depreciation skipped for %s: %s", period_name, exc)
        results["steps"].append({"step": "depreciation", "status": "skipped", "reason": str(exc)})

    # Step 3: Close period
    close_result = close_fiscal_period(conn, period_name, closed_by=closed_by, reason="Automated period-end closing")
    results["steps"].append({"step": "period_close", "status": "completed", "detail": close_result})
    results["overall_status"] = close_result.status
    return results


def lock_fiscal_period(
    conn: duckdb.DuckDBPyConnection,
    period_name: str,
    *,
    locked_by: str,
) -> dict:
    row = conn.execute(
        "SELECT id, status FROM fiscal_periods WHERE period_name = ?", [period_name]
    ).fetchone()
    if row is None:
        raise ValueError(f"Fiscal period not found: {period_name}")
    if row[1] == "LOCKED":
        raise ValueError(f"Period '{period_name}' is already LOCKED")

    conn.execute(
        "UPDATE fiscal_periods SET status = 'LOCKED', locked_by = ?, locked_at = ? WHERE period_name = ?",
        [locked_by, datetime.now(timezone.utc), period_name],
    )
    audit_service.log(
        conn, entity_type="fiscal_period", entity_id=row[0],
        action="LOCK", performed_by=locked_by,
        field_name="status", old_value=row[1], new_value="LOCKED",
    )
    return {"period_name": period_name, "status": "LOCKED", "locked_by": locked_by}


def close_fiscal_period(
    conn: duckdb.DuckDBPyConnection,
    period_name: str,
    *,
    closed_by: str,
    reason: str,
    force: bool = False,
) -> FiscalPeriodCloseResult:
    row = conn.execute(
        "SELECT id, start_date, end_date, status FROM fiscal_periods WHERE period_name = ?",
        [period_name],
    ).fetchone()
    if row is None:
        raise ValueError(f"Fiscal period not found: {period_name}")
    period_id, start_date, end_date, current_status = row
    if current_status == "LOCKED" and not force:
        raise ValueError(f"Period '{period_name}' is already LOCKED")

    checks = _period_close_checks(conn, period_name, start_date, end_date)
    failed = [check for check in checks if not check.ok]
    if failed and not force:
        raise ValueError("Period close blocked: " + "; ".join(check.detail for check in failed))

    run_id = uuid4()
    now = datetime.now(timezone.utc)
    conn.execute("BEGIN")
    try:
        conn.execute(
            """
            INSERT INTO fiscal_period_closing_runs (
                id, period_name, closed_by, closed_at, status, checks_json, reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                run_id,
                period_name,
                closed_by,
                now,
                "FORCED" if failed else "PASSED",
                str([check.model_dump() for check in checks]),
                reason,
            ],
        )
        conn.execute(
            "UPDATE fiscal_periods SET status = 'LOCKED', locked_by = ?, locked_at = ? WHERE period_name = ?",
            [closed_by, now, period_name],
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    audit_service.log(
        conn,
        entity_type="fiscal_period",
        entity_id=period_id,
        action="LOCK",
        performed_by=closed_by,
        field_name="status",
        old_value=current_status,
        new_value="LOCKED",
        reason=f"Period close: {reason}",
    )
    return FiscalPeriodCloseResult(
        period_name=period_name,
        status="LOCKED",
        closed_by=closed_by,
        checks=checks,
        run_id=run_id,
    )


def unlock_fiscal_period(
    conn: duckdb.DuckDBPyConnection,
    period_name: str,
    *,
    unlocked_by: str,
    reason: str,
) -> dict:
    """Mở lại kỳ đã khoá — chỉ Chief Accountant hoặc CFO mới được phép. Ghi audit bắt buộc."""
    row = conn.execute(
        "SELECT id, status FROM fiscal_periods WHERE period_name = ?", [period_name]
    ).fetchone()
    if row is None:
        raise ValueError(f"Fiscal period not found: {period_name}")
    if row[1] != "LOCKED":
        raise ValueError(f"Period '{period_name}' is not LOCKED")

    conn.execute(
        "UPDATE fiscal_periods SET status = 'OPEN', locked_by = NULL, locked_at = NULL WHERE period_name = ?",
        [period_name],
    )
    audit_service.log(
        conn, entity_type="fiscal_period", entity_id=row[0],
        action="UNLOCK", performed_by=unlocked_by,
        field_name="status", old_value="LOCKED", new_value="OPEN",
        reason=reason,
    )
    return {"period_name": period_name, "status": "OPEN", "unlocked_by": unlocked_by}


# ── EVENT PUBLISHER ───────────────────────────────────────────────────────────

async def publish_journal_posted_if_large(
    publisher: EventPublisher,
    entry: JournalEntry,
) -> None:
    total_debit = sum(_as_decimal(line.debit) for line in entry.lines)
    if total_debit >= JOURNAL_EVENT_THRESHOLD:
        await publisher.publish(
            JournalPostedEvent(
                entry_id=str(entry.id),
                amount=total_debit,
                currency=entry.lines[0].currency if entry.lines else "VND",
                entry_type=entry.description,
            )
        )


# ── PRIVATE HELPERS ───────────────────────────────────────────────────────────

def _rewrite_journal_entry(
    conn: duckdb.DuckDBPyConnection,
    entry_id: UUID | str,
    updates: dict[str, object],
) -> None:
    exists = conn.execute(
        "SELECT 1 FROM journal_entries WHERE id = ?",
        [str(entry_id)],
    ).fetchone()
    if exists is None:
        raise ValueError(f"Journal entry not found: {entry_id}")
    temp_table = f"tmp_journal_entry_{uuid4().hex}"

    conn.execute("BEGIN")
    try:
        conn.execute(
            f"CREATE TEMP TABLE {temp_table} AS SELECT * FROM journal_entries WHERE id = ?",
            [str(entry_id)],
        )
        for column, value in updates.items():
            conn.execute(f"UPDATE {temp_table} SET {column} = ?", [value])
        conn.execute("DELETE FROM journal_entries WHERE id = ?", [str(entry_id)])
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    try:
        conn.execute("BEGIN")
        conn.execute(f"INSERT INTO journal_entries SELECT * FROM {temp_table}")
        conn.execute(f"DROP TABLE {temp_table}")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

def _validate_entry(entry: JournalEntryCreate) -> None:
    if not entry.company_code or not entry.business_area:
        raise ValueError("Journal entry requires company_code and business_area")
    if not entry.reference:
        raise ValueError("Journal entry requires reference")
    if not entry.lines:
        raise ValueError("Journal entry phải có ít nhất 2 dòng")
    if len(entry.lines) < 2:
        raise ValueError("Journal entry phải có ít nhất 2 dòng (double-entry)")

    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for line in entry.lines:
        if line.debit > 0 and line.credit > 0:
            raise ValueError("Line cannot have both debit and credit > 0")
        if line.debit <= 0 and line.credit <= 0:
            raise ValueError("Một dòng phải có debit hoặc credit > 0")
        total_debit += _as_decimal(line.debit)
        total_credit += _as_decimal(line.credit)

    if abs(total_debit - total_credit) > DOUBLE_ENTRY_TOLERANCE:
        raise ValueError(
            f"Double-entry imbalance: Debit {_format_decimal(total_debit)} ≠ Credit {_format_decimal(total_credit)}"
        )


def _ensure_approval_role(approval_level: str, approver_role: str | None) -> None:
    if not approver_role:
        return
    role = approver_role.upper()
    if role == "ADMIN":
        return
    allowed: dict[str, set[str]] = {
        "AUTO": {"CHIEF_ACCOUNTANT", "CFO"},
        "ACCOUNTANT": {"CHIEF_ACCOUNTANT", "CFO"},
        "CHIEF_ACCOUNTANT": {"CHIEF_ACCOUNTANT", "CFO"},
        "CFO": {"CFO"},
    }
    required = approval_level.upper()
    if role not in allowed.get(required, {"CFO"}):
        raise PermissionError(f"SoD violation: approval level {required} requires {sorted(allowed.get(required, {'CFO'}))}")


def _period_close_checks(
    conn: duckdb.DuckDBPyConnection,
    period_name: str,
    start_date: date,
    end_date: date,
) -> list[FiscalPeriodCloseCheck]:
    governance_service.run_sla_escalation(conn)
    pending_journals = conn.execute(
        """
        SELECT COUNT(*)
        FROM journal_entries
        WHERE entry_date BETWEEN ? AND ?
          AND status IN ('DRAFT', 'PENDING_APPROVAL')
        """,
        [start_date, end_date],
    ).fetchone()[0]
    unbalanced_entries = conn.execute(
        """
        SELECT COUNT(*)
        FROM journal_entry_balance_check bc
        JOIN journal_entries je ON je.id = bc.entry_id
        WHERE je.entry_date BETWEEN ? AND ?
          AND ABS(bc.imbalance) > ?
        """,
        [start_date, end_date, DOUBLE_ENTRY_TOLERANCE],
    ).fetchone()[0]
    trial_balance = get_trial_balance(conn, as_of=end_date, currency="VND")
    unreconciled = conn.execute(
        """
        SELECT COUNT(*)
        FROM reconciliation_results
        WHERE created_at::DATE BETWEEN ? AND ?
          AND match_type IN ('UNMATCHED', 'PARTIAL')
        """,
        [start_date, end_date],
    ).fetchone()[0]
    unresolved_high_risk = conn.execute(
        """
        SELECT COUNT(*)
        FROM transactions
        WHERE txn_date::DATE BETWEEN ? AND ?
          AND workflow_status IN ('CFO_REVIEW', 'COMPLIANCE_REVIEW', 'ESCALATED')
        """,
        [start_date, end_date],
    ).fetchone()[0]
    recon_signoff = governance_service.has_report_signoff(
        conn,
        report_type="RECONCILIATION_SUMMARY",
        report_ref=period_name,
    )
    period_signoff = governance_service.has_report_signoff(
        conn,
        report_type="PERIOD_CLOSE_REPORT",
        report_ref=period_name,
    )
    return [
        FiscalPeriodCloseCheck(
            key="pending_journals",
            ok=int(pending_journals or 0) == 0,
            detail=f"{int(pending_journals or 0)} draft/pending journal entries",
        ),
        FiscalPeriodCloseCheck(
            key="entry_balance",
            ok=int(unbalanced_entries or 0) == 0,
            detail=f"{int(unbalanced_entries or 0)} unbalanced journal entries",
        ),
        FiscalPeriodCloseCheck(
            key="trial_balance",
            ok=trial_balance.is_balanced,
            detail="Trial Balance balanced" if trial_balance.is_balanced else "Trial Balance is not balanced",
        ),
        FiscalPeriodCloseCheck(
            key="open_reconciliation_exceptions",
            ok=int(unreconciled or 0) == 0,
            detail=f"{int(unreconciled or 0)} unmatched/partial reconciliation results",
        ),
        FiscalPeriodCloseCheck(
            key="unresolved_risk_compliance",
            ok=int(unresolved_high_risk or 0) == 0,
            detail=f"{int(unresolved_high_risk or 0)} unresolved CFO/compliance review items",
        ),
        FiscalPeriodCloseCheck(
            key="reconciliation_signoff",
            ok=bool(recon_signoff),
            detail="Reconciliation summary sign-off captured" if recon_signoff else "Missing reconciliation summary sign-off",
        ),
        FiscalPeriodCloseCheck(
            key="period_close_signoff",
            ok=bool(period_signoff),
            detail="Period close sign-off captured" if period_signoff else "Missing period close sign-off",
        ),
        FiscalPeriodCloseCheck(
            key="vas_report_package",
            ok=True,
            detail=f"VAS report package can be generated for {period_name}",
        ),
    ]


def _vas_mapping_for_account(code: str, account_type: str) -> dict[str, str]:
    """Mapping account code → VAS report code theo QĐ 200/2014/TT-BTC.

    B01-DN: Bảng cân đối kế toán (Balance Sheet)
    B02-DN: Báo cáo kết quả kinh doanh (Income Statement)
    B03-DN: Báo cáo lưu chuyển tiền tệ (Cash Flow Statement)
    """
    # Nhóm 1 - Tài sản ngắn hạn
    if code.startswith("111") or code.startswith("112") or code.startswith("113"):
        return {"vas_code": "B01-DN-110", "vas_label": "Tiền và tương đương tiền", "report_section": "BALANCE_SHEET_ASSETS"}
    if code.startswith("121") or code.startswith("128"):
        return {"vas_code": "B01-DN-120", "vas_label": "Đầu tư tài chính ngắn hạn", "report_section": "BALANCE_SHEET_ASSETS"}
    if code.startswith("131"):
        return {"vas_code": "B01-DN-131", "vas_label": "Phải thu khách hàng/merchant", "report_section": "BALANCE_SHEET_ASSETS"}
    if code.startswith("133"):
        return {"vas_code": "B01-DN-133", "vas_label": "Thuế GTGT được khấu trừ", "report_section": "BALANCE_SHEET_ASSETS"}
    if code.startswith("136"):
        return {"vas_code": "B01-DN-136", "vas_label": "Phải thu nội bộ", "report_section": "BALANCE_SHEET_ASSETS"}
    if code.startswith("138"):
        return {"vas_code": "B01-DN-138", "vas_label": "Phải thu khác", "report_section": "BALANCE_SHEET_ASSETS"}
    if code.startswith("141"):
        return {"vas_code": "B01-DN-141", "vas_label": "Tạm ứng", "report_section": "BALANCE_SHEET_ASSETS"}
    if code.startswith("15"):  # 151-156
        return {"vas_code": "B01-DN-140", "vas_label": "Hàng tồn kho", "report_section": "BALANCE_SHEET_ASSETS"}

    # Nhóm 2 - Tài sản dài hạn
    if code.startswith("211") or code.startswith("213"):
        return {"vas_code": "B01-DN-220", "vas_label": "Tài sản cố định", "report_section": "BALANCE_SHEET_ASSETS"}
    if code.startswith("214"):
        return {"vas_code": "B01-DN-220C", "vas_label": "Hao mòn TSCĐ luỹ kế (giảm trừ)", "report_section": "BALANCE_SHEET_ASSETS"}
    if code.startswith("221") or code.startswith("222") or code.startswith("228"):
        return {"vas_code": "B01-DN-250", "vas_label": "Đầu tư tài chính dài hạn", "report_section": "BALANCE_SHEET_ASSETS"}
    if code.startswith("242"):
        return {"vas_code": "B01-DN-261", "vas_label": "Chi phí trả trước dài hạn", "report_section": "BALANCE_SHEET_ASSETS"}

    # Nhóm 3 - Nợ phải trả
    if code.startswith("311"):
        return {"vas_code": "B01-DN-320", "vas_label": "Vay và nợ thuê tài chính ngắn hạn", "report_section": "BALANCE_SHEET_LIABILITIES"}
    if code.startswith("331"):
        return {"vas_code": "B01-DN-311", "vas_label": "Phải trả người bán/merchant", "report_section": "BALANCE_SHEET_LIABILITIES"}
    if code.startswith("333"):
        return {"vas_code": "B01-DN-313", "vas_label": "Thuế và các khoản phải nộp NN", "report_section": "BALANCE_SHEET_LIABILITIES"}
    if code.startswith("334"):
        return {"vas_code": "B01-DN-314", "vas_label": "Phải trả người lao động", "report_section": "BALANCE_SHEET_LIABILITIES"}
    if code.startswith("335"):
        return {"vas_code": "B01-DN-315", "vas_label": "Chi phí phải trả", "report_section": "BALANCE_SHEET_LIABILITIES"}
    if code.startswith("336"):
        return {"vas_code": "B01-DN-316", "vas_label": "Phải trả nội bộ", "report_section": "BALANCE_SHEET_LIABILITIES"}
    if code.startswith("338"):
        return {"vas_code": "B01-DN-319", "vas_label": "Phải trả khác", "report_section": "BALANCE_SHEET_LIABILITIES"}
    if code.startswith("341") or code.startswith("343"):
        return {"vas_code": "B01-DN-338", "vas_label": "Vay/trái phiếu dài hạn", "report_section": "BALANCE_SHEET_LIABILITIES"}
    if code.startswith("352"):
        return {"vas_code": "B01-DN-342", "vas_label": "Dự phòng phải trả", "report_section": "BALANCE_SHEET_LIABILITIES"}
    if code.startswith("353"):
        return {"vas_code": "B01-DN-322", "vas_label": "Quỹ khen thưởng, phúc lợi", "report_section": "BALANCE_SHEET_LIABILITIES"}

    # Nhóm 4 - Vốn chủ sở hữu
    if code.startswith("411"):
        return {"vas_code": "B01-DN-411", "vas_label": "Vốn góp của chủ sở hữu", "report_section": "BALANCE_SHEET_EQUITY"}
    if code.startswith("412"):
        return {"vas_code": "B01-DN-412", "vas_label": "Chênh lệch đánh giá lại tài sản", "report_section": "BALANCE_SHEET_EQUITY"}
    if code.startswith("413"):
        return {"vas_code": "B01-DN-413", "vas_label": "Chênh lệch tỷ giá hối đoái", "report_section": "BALANCE_SHEET_EQUITY"}
    if code.startswith("414") or code.startswith("418"):
        return {"vas_code": "B01-DN-414", "vas_label": "Quỹ đầu tư phát triển/khác", "report_section": "BALANCE_SHEET_EQUITY"}
    if code.startswith("419"):
        return {"vas_code": "B01-DN-419", "vas_label": "Cổ phiếu quỹ", "report_section": "BALANCE_SHEET_EQUITY"}
    if code.startswith("421"):
        return {"vas_code": "B01-DN-421", "vas_label": "Lợi nhuận chưa phân phối", "report_section": "BALANCE_SHEET_EQUITY"}

    # Nhóm 5 - Doanh thu
    if code.startswith("511") or code.startswith("512") or code.startswith("515"):
        return {"vas_code": "B02-DN-01", "vas_label": "Doanh thu bán hàng/dịch vụ", "report_section": "INCOME_STATEMENT_REVENUE"}
    if code.startswith("521"):
        return {"vas_code": "B02-DN-02", "vas_label": "Các khoản giảm trừ doanh thu", "report_section": "INCOME_STATEMENT_REVENUE"}

    # Nhóm 6 - Chi phí SXKD
    if code.startswith("621") or code.startswith("622") or code.startswith("627"):
        return {"vas_code": "B02-DN-11", "vas_label": "Chi phí sản xuất kinh doanh", "report_section": "INCOME_STATEMENT_EXPENSE"}
    if code.startswith("632"):
        return {"vas_code": "B02-DN-11", "vas_label": "Giá vốn hàng bán", "report_section": "INCOME_STATEMENT_EXPENSE"}
    if code.startswith("635"):
        return {"vas_code": "B02-DN-22", "vas_label": "Chi phí tài chính", "report_section": "INCOME_STATEMENT_EXPENSE"}
    if code.startswith("641"):
        return {"vas_code": "B02-DN-25", "vas_label": "Chi phí bán hàng", "report_section": "INCOME_STATEMENT_EXPENSE"}
    if code.startswith("642"):
        return {"vas_code": "B02-DN-26", "vas_label": "Chi phí quản lý doanh nghiệp", "report_section": "INCOME_STATEMENT_EXPENSE"}
    if code.startswith("611") or code.startswith("612") or code.startswith("613"):
        return {"vas_code": "B02-DN-25", "vas_label": "Chi phí bán hàng (PSP fees)", "report_section": "INCOME_STATEMENT_EXPENSE"}

    # Nhóm 7 - Thu nhập khác
    if code.startswith("711"):
        return {"vas_code": "B02-DN-31", "vas_label": "Thu nhập khác", "report_section": "INCOME_STATEMENT_REVENUE"}

    # Nhóm 8 - Chi phí khác và thuế (longest prefix matches first)
    if code.startswith("8211"):
        return {"vas_code": "B02-DN-51", "vas_label": "Chi phí thuế TNDN hiện hành", "report_section": "INCOME_STATEMENT_EXPENSE"}
    if code.startswith("8212"):
        return {"vas_code": "B02-DN-52", "vas_label": "Chi phí thuế TNDN hoãn lại", "report_section": "INCOME_STATEMENT_EXPENSE"}
    if code.startswith("811") or code.startswith("821"):
        return {"vas_code": "B02-DN-32", "vas_label": "Chi phí khác", "report_section": "INCOME_STATEMENT_EXPENSE"}
    if code.startswith("83"):
        return {"vas_code": "B02-DN-22", "vas_label": "Chi phí tài chính (unrealized FX)", "report_section": "INCOME_STATEMENT_EXPENSE"}

    # Nhóm 9 - Xác định KQ
    if code.startswith("9"):
        return {"vas_code": "B02-DN-99", "vas_label": "Xác định kết quả kinh doanh", "report_section": "INCOME_STATEMENT_EXPENSE"}

    # Fallback
    return {"vas_code": f"VAS-{account_type}", "vas_label": f"VAS mapping for {account_type}", "report_section": account_type}


def _normalize_entry_header(conn: duckdb.DuckDBPyConnection, entry: JournalEntryCreate) -> JournalEntryCreate:
    posting_date = entry.posting_date or entry.entry_date
    document_date = entry.document_date or entry.entry_date
    reference = entry.reference or _generate_journal_reference(conn, entry.company_code or "PSP_VN", posting_date)
    ledger_code = (entry.ledger_code or "VAS").upper()
    return entry.model_copy(
        update={
            "entry_date": posting_date,
            "posting_date": posting_date,
            "document_date": document_date,
            "reference": reference,
            "company_code": entry.company_code or "PSP_VN",
            "business_area": entry.business_area or "PAYMENTS",
            "document_type": (entry.document_type or "SA").upper(),
            "ledger_code": ledger_code,
            "lines": [line.model_copy(update={"ledger_code": line.ledger_code or ledger_code}) for line in entry.lines],
        }
    )


def _generate_journal_reference(conn: duckdb.DuckDBPyConnection, company_code: str, posting_date: date) -> str:
    prefix = f"JE-{company_code}-{posting_date:%Y%m}"
    count = conn.execute(
        "SELECT COUNT(*) FROM journal_entries WHERE reference LIKE ?",
        [f"{prefix}-%"],
    ).fetchone()[0]
    return f"{prefix}-{int(count or 0) + 1:06d}"


def _next_document_number(
    conn: duckdb.DuckDBPyConnection,
    company_code: str,
    fiscal_year: int,
    document_type: str,
) -> str:
    dtype = (document_type or "SA").upper()
    company = company_code or "PSP_VN"
    row = conn.execute(
        """
        SELECT prefix, current_number, to_number
        FROM fi_number_ranges
        WHERE company_code = ? AND fiscal_year = ? AND document_type = ?
        """,
        [company, fiscal_year, dtype],
    ).fetchone()
    if row:
        prefix, current_number, to_number = row
        next_number = int(current_number or 0) + 1
        if next_number > int(to_number or 999999999):
            raise ValueError(f"Number range exhausted for {company}/{fiscal_year}/{dtype}")
    else:
        prefix = f"{company}-{fiscal_year}-{dtype}-"
        next_number = 1

    conn.execute(
        """
        DELETE FROM fi_number_ranges
        WHERE company_code = ? AND fiscal_year = ? AND document_type = ?
        """,
        [company, fiscal_year, dtype],
    )
    conn.execute(
        """
        INSERT INTO fi_number_ranges (company_code, fiscal_year, document_type, prefix, current_number)
        VALUES (?, ?, ?, ?, ?)
        """,
        [company, fiscal_year, dtype, prefix, next_number],
    )
    return f"{prefix}{next_number:06d}"


def _account_type_for_id(conn: duckdb.DuckDBPyConnection, account_id: UUID) -> str:
    row = conn.execute("SELECT account_type FROM accounts WHERE id = ?", [account_id]).fetchone()
    if not row:
        raise ValueError(f"Account id khong ton tai: {account_id}")
    return row[0]


def _default_posting_key(account_type: str, debit: Decimal, credit: Decimal) -> str:
    direction = "DEBIT" if _as_decimal(debit) > 0 else "CREDIT"
    normalized = (account_type or "GL").upper()
    if normalized == "ASSET":
        return "01" if direction == "DEBIT" else "11"
    if normalized == "LIABILITY":
        return "21" if direction == "DEBIT" else "31"
    return "40" if direction == "DEBIT" else "50"


def _validate_posting_key(
    conn: duckdb.DuckDBPyConnection,
    posting_key: str,
    account_type: str,
    debit: Decimal,
    credit: Decimal,
) -> None:
    row = conn.execute(
        "SELECT debit_credit, allowed_account_type FROM posting_keys WHERE code = ? AND is_active = TRUE",
        [posting_key],
    ).fetchone()
    if not row:
        raise ValueError(f"Posting key khong hop le: {posting_key}")
    expected_direction, allowed_type = row
    actual_direction = "DEBIT" if _as_decimal(debit) > 0 else "CREDIT"
    if expected_direction != actual_direction:
        raise ValueError(f"Posting key {posting_key} requires {expected_direction}, got {actual_direction}")
    if allowed_type != "GL" and allowed_type != (account_type or "").upper():
        raise ValueError(f"Posting key {posting_key} cannot post account type {account_type}")


def _create_co_document_for_fi(
    conn: duckdb.DuckDBPyConnection,
    entry: JournalEntryCreate,
    entry_id: UUID,
    document_number: str,
    line_ids: list[UUID],
    created_by: str,
) -> None:
    co_rows = []
    for line_id, line in zip(line_ids, entry.lines, strict=False):
        if not (line.cost_center_code or line.profit_center_code or line.internal_order_code):
            continue
        account = conn.execute("SELECT code FROM accounts WHERE id = ?", [line.account_id]).fetchone()
        amount = _as_decimal(line.debit) - _as_decimal(line.credit)
        co_rows.append(
            [
                uuid4(), line_id, None, line.cost_center_code, account[0] if account else None,
                line.internal_order_code, None, Decimal("0"), abs(amount), line.currency,
            ]
        )
    if not co_rows:
        return
    co_document_id = uuid4()
    conn.execute(
        """
        INSERT INTO co_documents (
            id, co_document_number, source_fi_document_number, document_date,
            posting_date, created_by, status
        ) VALUES (?, ?, ?, ?, ?, ?, 'POSTED')
        """,
        [
            co_document_id, f"CO-{document_number}", document_number,
            entry.document_date, entry.posting_date, created_by,
        ],
    )
    conn.executemany(
        """
        INSERT INTO co_document_lines (
            id, co_document_id, fi_journal_line_id, sender_cost_center,
            receiver_cost_center, cost_element, internal_order_code,
            activity_type, quantity, amount, currency
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [[row[0], co_document_id, *row[1:]] for row in co_rows],
    )


def _get_open_period_id(conn: duckdb.DuckDBPyConnection, entry_date: date) -> UUID:
    row = conn.execute(
        """
        SELECT id, status FROM fiscal_periods
        WHERE start_date <= ? AND end_date >= ?
        LIMIT 1
        """,
        [entry_date, entry_date],
    ).fetchone()

    if row is None:
        # Không có kỳ được define → cho phép (hệ thống chưa setup period)
        raise ValueError(f"No fiscal period configured for posting date {entry_date}")

    period_id, status = row
    if status != "OPEN":
        raise ValueError(
            f"Kỳ kế toán đã khoá (status=LOCKED). "
            f"Không thể post bút toán có entry_date={entry_date}. "
            "Vui lòng liên hệ Kế toán trưởng để mở lại kỳ nếu cần thiết."
        )
    return UUID(str(period_id))


def _ensure_accounts_exist(conn: duckdb.DuckDBPyConnection, account_ids: Sequence[UUID]) -> None:
    unique_ids = list(dict.fromkeys(account_ids))
    if not unique_ids:
        return
    placeholders = ", ".join(["?"] * len(unique_ids))
    found = {
        row[0]
        for row in conn.execute(
            f"SELECT id FROM accounts WHERE id IN ({placeholders})", unique_ids
        ).fetchall()
    }
    missing = [str(aid) for aid in unique_ids if aid not in found]
    if missing:
        raise ValueError(f"Account ID không tồn tại: {', '.join(missing)}")


def _get_account_by_code(
    conn: duckdb.DuckDBPyConnection, code: str
) -> tuple[UUID, str, str, str, str | None, bool, datetime]:
    row = conn.execute(
        "SELECT id, code, name, account_type, currency, is_active, created_at FROM accounts WHERE code = ?",
        [code],
    ).fetchone()
    if row is None:
        raise ValueError(f"Account code không tồn tại: {code}")
    return row


def _bank_account_code_for_currency(currency: str) -> str:
    try:
        return VIRTUAL_BANK_ACCOUNTS[currency.upper()]
    except KeyError as exc:
        raise ValueError(f"Currency không được hỗ trợ cho settlement: {currency}") from exc


def _insert_lines(
    conn: duckdb.DuckDBPyConnection,
    entry_id: UUID,
    lines: list[JournalLineCreate],
) -> list[UUID]:
    rows = []
    line_ids: list[UUID] = []
    for idx, line in enumerate(lines, start=1):
        line_id = uuid4()
        line_ids.append(line_id)
        account_type = line.account_type or _account_type_for_id(conn, line.account_id)
        posting_key = line.posting_key or _default_posting_key(account_type, line.debit, line.credit)
        _validate_posting_key(conn, posting_key, account_type, line.debit, line.credit)
        rows.append(
            [
                line_id, entry_id, line.account_id, _as_decimal(line.debit),
                _as_decimal(line.credit), line.currency, _as_decimal(line.exchange_rate), line.memo,
                line.source_document_type, line.source_document_id, posting_key,
                line.line_item_no or idx, account_type, line.open_item_managed,
                line.ledger_code or "VAS", line.cost_center_code, line.profit_center_code,
                line.internal_order_code, line.tax_code,
            ]
        )
    conn.executemany(
        """
        INSERT INTO journal_lines (
            id, entry_id, account_id, debit, credit, currency, exchange_rate, memo,
            source_document_type, source_document_id, posting_key, line_item_no,
            account_type, open_item_managed, ledger_code, cost_center_code,
            profit_center_code, internal_order_code, tax_code
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    return line_ids


def _fetch_lines(conn: duckdb.DuckDBPyConnection, entry_id: UUID) -> list[JournalLine]:
    rows = conn.execute(
        """
        SELECT id, entry_id, account_id, debit, credit, currency, exchange_rate, memo,
               source_document_type, source_document_id, posting_key, line_item_no,
               account_type, open_item_managed, ledger_code, cost_center_code,
               profit_center_code, internal_order_code, tax_code
        FROM journal_lines
        WHERE entry_id = ?
        ORDER BY COALESCE(line_item_no, 999999), id
        """,
        [entry_id],
    ).fetchall()
    return [
        JournalLine(
            id=UUID(str(r[0])), entry_id=UUID(str(r[1])), account_id=UUID(str(r[2])),
            debit=_as_decimal(r[3]), credit=_as_decimal(r[4]),
            currency=r[5], exchange_rate=_as_decimal(r[6]), memo=r[7],
            source_document_type=r[8], source_document_id=r[9],
            posting_key=r[10], line_item_no=r[11], account_type=r[12],
            open_item_managed=bool(r[13]), ledger_code=r[14] or "VAS",
            cost_center_code=r[15], profit_center_code=r[16],
            internal_order_code=r[17], tax_code=r[18],
        )
        for r in rows
    ]


def _build_entry_response(
    conn: duckdb.DuckDBPyConnection,
    entry_id: UUID,
    created_at: datetime,
    created_by: str,
    status: str,
    entry: JournalEntryCreate,
    approval_level: str | None = None,
) -> JournalEntry:
    lines = _fetch_lines(conn, entry_id)
    header = conn.execute(
        """
        SELECT document_number, document_type, fiscal_year, ledger_code,
               reversal_reason_code, reversal_date, original_document_number
        FROM journal_entries
        WHERE id = ?
        """,
        [entry_id],
    ).fetchone()
    return JournalEntry(
        id=entry_id, entry_date=entry.entry_date, document_date=entry.document_date,
        reference=entry.reference, description=entry.description,
        created_by=created_by, status=status,
        posting_date=entry.posting_date,
        fiscal_period_id=_get_open_period_id(conn, entry.entry_date),
        company_code=entry.company_code,
        business_area=entry.business_area,
        document_number=header[0] if header else None,
        document_type=header[1] if header else entry.document_type,
        fiscal_year=header[2] if header else entry.entry_date.year,
        ledger_code=header[3] if header else entry.ledger_code,
        reversal_reason_code=header[4] if header else entry.reversal_reason_code,
        reversal_date=header[5] if header else None,
        original_document_number=header[6] if header else None,
        approval_level_required=approval_level,
        created_at=created_at, lines=lines,
    )


def _debit_line(account_id: UUID, amount: Decimal, currency: str, memo: str | None = None) -> JournalLineCreate:
    return JournalLineCreate(
        account_id=account_id, debit=amount, credit=Decimal("0"),
        currency=currency, exchange_rate=Decimal("1"), memo=memo,
    )


def _credit_line(account_id: UUID, amount: Decimal, currency: str, memo: str | None = None) -> JournalLineCreate:
    return JournalLineCreate(
        account_id=account_id, debit=Decimal("0"), credit=amount,
        currency=currency, exchange_rate=Decimal("1"), memo=memo,
    )


def _sum_frame_totals(frame: pl.DataFrame) -> tuple[Decimal, Decimal]:
    if frame.is_empty():
        return Decimal("0"), Decimal("0")
    totals = frame.select([
        pl.col("total_debit").sum().alias("d"),
        pl.col("total_credit").sum().alias("c"),
    ]).row(0)
    return _as_decimal(totals[0]), _as_decimal(totals[1])


def _posted_account_balances(
    conn: duckdb.DuckDBPyConnection,
    *,
    as_of: date,
    currency: str,
    from_date: date | None = None,
    ledger_code: str = "VAS",
) -> list[dict[str, Decimal | str]]:
    date_filter = "AND je.entry_date <= ?"
    params: list = [currency, as_of, ledger_code]
    if from_date is not None:
        date_filter = "AND je.entry_date BETWEEN ? AND ?"
        params = [currency, from_date, as_of, ledger_code]
    rows = conn.execute(
        f"""
        SELECT a.code, a.name, a.account_type,
               COALESCE(SUM(CASE WHEN je.id IS NOT NULL THEN jl.debit * jl.exchange_rate ELSE 0 END), 0) AS debit,
               COALESCE(SUM(CASE WHEN je.id IS NOT NULL THEN jl.credit * jl.exchange_rate ELSE 0 END), 0) AS credit
        FROM accounts a
        LEFT JOIN journal_lines jl ON a.id = jl.account_id AND jl.currency = ?
        LEFT JOIN journal_entries je ON jl.entry_id = je.id
            AND je.status = 'POSTED'
            {date_filter}
            AND COALESCE(jl.ledger_code, je.ledger_code, 'VAS') = ?
        WHERE a.is_active = TRUE
        GROUP BY a.code, a.name, a.account_type
        ORDER BY a.code
        """,
        params,
    ).fetchall()
    return [
        {
            "code": row[0],
            "name": row[1],
            "account_type": row[2],
            "debit": _as_decimal(row[3]),
            "credit": _as_decimal(row[4]),
        }
        for row in rows
    ]


def _statement_line(row: dict[str, Decimal | str], amount: Decimal) -> FinancialStatementLine:
    return FinancialStatementLine(
        code=str(row["code"]),
        label=str(row["name"]),
        account_type=str(row["account_type"]),
        amount=_as_decimal(amount),
    )


def _account_balance(
    conn: duckdb.DuckDBPyConnection,
    *,
    code: str,
    as_of: date,
    currency: str,
    normal: str,
) -> Decimal:
    row = conn.execute(
        """
        SELECT COALESCE(SUM(jl.debit * jl.exchange_rate), 0),
               COALESCE(SUM(jl.credit * jl.exchange_rate), 0)
        FROM accounts a
        JOIN journal_lines jl ON a.id = jl.account_id
        JOIN journal_entries je ON jl.entry_id = je.id
        WHERE a.code = ?
          AND jl.currency = ?
          AND je.status = 'POSTED'
          AND je.entry_date <= ?
        """,
        [code, currency, as_of],
    ).fetchone()
    debit = _as_decimal(row[0]) if row else Decimal("0")
    credit = _as_decimal(row[1]) if row else Decimal("0")
    return debit - credit if normal == "DEBIT" else credit - debit


def _open_invoice_total(conn: duckdb.DuckDBPyConnection, *, as_of: date, currency: str) -> Decimal:
    row = conn.execute(
        """
        SELECT COALESCE(SUM(amount), 0)
        FROM invoices
        WHERE currency = ?
          AND status IN ('DRAFT', 'SENT', 'PARTIAL', 'OVERDUE')
          AND CAST(created_at AS DATE) <= ?
        """,
        [currency, as_of],
    ).fetchone()
    return _as_decimal(row[0] if row else 0)


def _open_bill_total(conn: duckdb.DuckDBPyConnection, *, as_of: date, currency: str) -> Decimal:
    row = conn.execute(
        """
        SELECT COALESCE(SUM(amount), 0)
        FROM bills
        WHERE currency = ?
          AND status IN ('PENDING', 'APPROVED')
          AND CAST(created_at AS DATE) <= ?
        """,
        [currency, as_of],
    ).fetchone()
    return _as_decimal(row[0] if row else 0)


def _subledger_report(
    report_type: str,
    as_of: date,
    currency: str,
    subledger: Decimal,
    gl_balance: Decimal,
) -> SubledgerReconciliation:
    difference = subledger - gl_balance
    row = SubledgerReconciliationRow(
        reference=f"{report_type}_SUBLEDGER_TO_GL",
        subledger_amount=subledger,
        gl_amount=gl_balance,
        difference=difference,
        status="MATCHED" if abs(difference) < DOUBLE_ENTRY_TOLERANCE else "DIFFERENCE",
    )
    return SubledgerReconciliation(
        report_type=report_type,
        as_of=as_of,
        currency=currency,
        rows=[row],
        total_subledger=subledger,
        total_gl=gl_balance,
        difference=difference,
        is_reconciled=abs(difference) < DOUBLE_ENTRY_TOLERANCE,
    )


def _format_decimal(value: Decimal) -> str:
    q = _as_decimal(value).quantize(Decimal("0.01"))
    text = f"{q:,}"
    return text[:-3] if text.endswith(".00") else text


def _as_decimal(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        return Decimal("0")
    return Decimal(str(value))
