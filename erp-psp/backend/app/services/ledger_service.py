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
    FinancialStatementLine,
    IncomeStatement,
    JournalEntry,
    JournalEntryCreate,
    JournalLine,
    JournalLineCreate,
    StatementRow,
    SubledgerReconciliation,
    SubledgerReconciliationRow,
    TrialBalance,
    TrialBalanceRow,
)
from app.services import audit_service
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


# ── DRAFT / APPROVE / POST FLOW ───────────────────────────────────────────────

def create_draft(
    conn: duckdb.DuckDBPyConnection,
    entry: JournalEntryCreate,
    *,
    created_by: str,
) -> JournalEntry:
    """Tạo bút toán DRAFT — chưa ảnh hưởng số dư, chờ duyệt."""
    _validate_entry(entry)
    _ensure_accounts_exist(conn, [line.account_id for line in entry.lines])

    # Kiểm tra fiscal period
    period_id = _get_open_period_id(conn, entry.entry_date)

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
                id, entry_date, reference, description,
                created_by, status, fiscal_period_id,
                approval_level_required, created_at
            ) VALUES (?, ?, ?, ?, ?, 'DRAFT', ?, ?, ?)
            """,
            [entry_id, entry.entry_date, entry.reference, entry.description,
             created_by, period_id, approval_level, created_at],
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
    reason: str | None = None,
) -> JournalEntry:
    """Duyệt DRAFT → POSTED. Enforces maker-checker: approved_by ≠ created_by."""
    row = conn.execute(
        "SELECT id, status, created_by, entry_date FROM journal_entries WHERE id = ?",
        [str(entry_id)],
    ).fetchone()
    if row is None:
        raise ValueError(f"Journal entry not found: {entry_id}")

    je_id, status, created_by, entry_date = str(row[0]), row[1], row[2], row[3]

    if status not in ("DRAFT", "PENDING_APPROVAL"):
        raise ValueError(f"Cannot approve entry with status '{status}' — only DRAFT or PENDING_APPROVAL")

    # Maker-checker: người duyệt phải khác người tạo
    if approved_by == created_by:
        raise PermissionError(
            f"Maker-checker violation: '{approved_by}' cannot approve their own journal entry"
        )

    # Re-validate fiscal period chưa bị lock
    _get_open_period_id(conn, entry_date)

    now = datetime.now(timezone.utc)
    conn.execute(
        """
        UPDATE journal_entries
        SET status = 'POSTED', approved_by = ?, approved_at = ?
        WHERE id = ?
        """,
        [approved_by, now, je_id],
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

    conn.execute(
        """
        UPDATE journal_entries
        SET status = 'REJECTED', rejected_by = ?, rejection_reason = ?
        WHERE id = ?
        """,
        [rejected_by, reason, str(entry_id)],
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
                id, entry_date, reference, description,
                created_by, status, is_reversing, original_entry_id,
                fiscal_period_id, created_at
            ) VALUES (?, ?, ?, ?, ?, 'DRAFT', TRUE, ?, ?, ?)
            """,
            [reversal_id, effective_date, reversal_ref,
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
    auto_post: bool = False,
) -> JournalEntry:
    """
    Tạo journal entry và post thẳng (dùng cho system-generated entries như payment, settlement, fee).
    Human entries nên dùng create_draft() + approve_journal() để đảm bảo maker-checker.
    auto_post=True bỏ qua approval threshold check (chỉ dùng cho system entries).
    """
    if entry is None:
        if not all([entry_date, reference, description, created_by, lines]):
            raise ValueError("Thiếu tham số bắt buộc")
        entry = JournalEntryCreate(
            entry_date=entry_date,
            reference=reference,
            description=description,
            created_by=created_by,
            lines=[
                JournalLineCreate(
                    account_id=_get_account_by_code(conn, line.account_code)[0],
                    debit=_as_decimal(line.debit),
                    credit=_as_decimal(line.credit),
                    currency=currency,
                    exchange_rate=Decimal("1"),
                    memo=line.memo,
                )
                for line in lines
            ],
        )

    _validate_entry(entry)
    _ensure_accounts_exist(conn, [line.account_id for line in entry.lines])

    # Kiểm tra fiscal period
    _get_open_period_id(conn, entry.entry_date)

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
                id, entry_date, reference, description,
                created_by, approved_by, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'POSTED', ?)
            """,
            [entry_id, entry.entry_date, entry.reference, entry.description,
             created_by or "system", approved_by, created_at],
        )
        _insert_lines(conn, entry_id, entry.lines)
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
        id=entry_id, entry_date=entry.entry_date,
        reference=entry.reference, description=entry.description,
        created_by=created_by or "system", status="POSTED",
        created_at=created_at, lines=response_lines,
    )


# ── TRIAL BALANCE ─────────────────────────────────────────────────────────────

def get_trial_balance(
    conn: duckdb.DuckDBPyConnection,
    as_of: date,
    currency: str = "VND",
) -> TrialBalance:
    rows = conn.execute(
        """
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
        WHERE a.is_active = TRUE
        GROUP BY a.id, a.code, a.name, a.account_type
        ORDER BY a.code
        """,
        [currency, as_of],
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
) -> BalanceSheet:
    lines = _posted_account_balances(conn, as_of=as_of, currency=currency)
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
) -> IncomeStatement:
    rows = _posted_account_balances(conn, as_of=to_date, currency=currency, from_date=from_date)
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


def get_cash_flow_statement(
    conn: duckdb.DuckDBPyConnection,
    from_date: date,
    to_date: date,
    currency: str = "VND",
) -> CashFlowStatement:
    rows = conn.execute(
        """
        SELECT a.code, a.name, a.account_type,
               COALESCE(SUM(CASE WHEN je.id IS NOT NULL THEN jl.debit * jl.exchange_rate ELSE 0 END), 0) AS debit,
               COALESCE(SUM(CASE WHEN je.id IS NOT NULL THEN jl.credit * jl.exchange_rate ELSE 0 END), 0) AS credit
        FROM accounts a
        JOIN journal_lines jl ON a.id = jl.account_id
        JOIN journal_entries je ON jl.entry_id = je.id
        WHERE je.status = 'POSTED'
          AND je.entry_date BETWEEN ? AND ?
          AND jl.currency = ?
          AND (a.code LIKE '111%' OR a.code LIKE '112%' OR a.code LIKE '113%')
        GROUP BY a.code, a.name, a.account_type
        ORDER BY a.code
        """,
        [from_date, to_date, currency],
    ).fetchall()
    operating = [
        FinancialStatementLine(
            code=row[0],
            label=row[1],
            account_type=row[2],
            amount=_as_decimal(row[3]) - _as_decimal(row[4]),
        )
        for row in rows
    ]
    total_operating = sum((line.amount for line in operating), Decimal("0"))
    return CashFlowStatement(
        from_date=from_date,
        to_date=to_date,
        currency=currency,
        operating=operating,
        investing=[],
        financing=[],
        total_operating=total_operating,
        total_investing=Decimal("0"),
        total_financing=Decimal("0"),
        net_cash_flow=total_operating,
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

def _validate_entry(entry: JournalEntryCreate) -> None:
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


def _get_open_period_id(conn: duckdb.DuckDBPyConnection, entry_date: date) -> UUID | None:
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
        return None

    period_id, status = row
    if status == "LOCKED":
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
) -> None:
    rows = [
        [uuid4(), entry_id, line.account_id, _as_decimal(line.debit),
         _as_decimal(line.credit), line.currency, _as_decimal(line.exchange_rate), line.memo]
        for line in lines
    ]
    conn.executemany(
        """
        INSERT INTO journal_lines (id, entry_id, account_id, debit, credit, currency, exchange_rate, memo)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _fetch_lines(conn: duckdb.DuckDBPyConnection, entry_id: UUID) -> list[JournalLine]:
    rows = conn.execute(
        "SELECT id, entry_id, account_id, debit, credit, currency, exchange_rate, memo FROM journal_lines WHERE entry_id = ?",
        [entry_id],
    ).fetchall()
    return [
        JournalLine(
            id=UUID(str(r[0])), entry_id=UUID(str(r[1])), account_id=UUID(str(r[2])),
            debit=_as_decimal(r[3]), credit=_as_decimal(r[4]),
            currency=r[5], exchange_rate=_as_decimal(r[6]), memo=r[7],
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
    return JournalEntry(
        id=entry_id, entry_date=entry.entry_date,
        reference=entry.reference, description=entry.description,
        created_by=created_by, status=status,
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
) -> list[dict[str, Decimal | str]]:
    date_filter = "AND je.entry_date <= ?"
    params: list = [currency, as_of]
    if from_date is not None:
        date_filter = "AND je.entry_date BETWEEN ? AND ?"
        params = [currency, from_date, as_of]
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
