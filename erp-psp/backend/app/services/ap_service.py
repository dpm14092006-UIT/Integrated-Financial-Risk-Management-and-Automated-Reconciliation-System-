from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import duckdb
from fastapi import HTTPException, status

from app.schemas.finance import Bill, BillCreate, ForecastDay, PaymentForecast
from app.services import audit_service
from app.services.ledger_service import VIRTUAL_BANK_ACCOUNTS, JournalLineInput, post_journal_entry

# Fix: map bill category to the correct expense account code.
# Previously all bills were posted to 611 regardless of category.
_EXPENSE_ACCOUNT_BY_CATEGORY: dict[str, str] = {
    "ACQUIRING_FEE": "611",
    "CARD_NETWORK_FEE": "612",
    "BANK_FEE": "613",
    "STAFF": "642",
    "OFFICE": "642",
    "IT": "642",
    "MARKETING": "641",
}
_DEFAULT_EXPENSE_ACCOUNT = "642"


def _expense_account_for_category(category: str) -> str:
    return _EXPENSE_ACCOUNT_BY_CATEGORY.get(category.upper(), _DEFAULT_EXPENSE_ACCOUNT)


def _bank_account_for_currency(currency: str) -> str:
    """Return the virtual bank account code for the bill currency.

    Fix: mark_bill_paid was hardcoded to 1121 (VCB VND) for all bills.
    Bills denominated in USD or USDT must credit the matching bank account.
    """
    try:
        return VIRTUAL_BANK_ACCOUNTS[currency.upper()]
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported bill currency: {currency}",
        ) from exc


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _row_to_bill(row) -> Bill:
    return Bill(
        id=row[0],
        vendor_id=row[1],
        vendor_name=row[2],
        amount=row[3],
        currency=row[4],
        due_date=row[5],
        bill_ref=row[6],
        category=row[7],
        status=row[8],
        approved_by=row[9],
        approved_at=row[10],
        paid_at=row[11],
    )


def _get_bill(conn: duckdb.DuckDBPyConnection, bill_id: UUID) -> Bill:
    row = conn.execute(
        """
        SELECT id, vendor_id, vendor_name, amount, currency, due_date, bill_ref,
               category, status, approved_by, approved_at, paid_at
        FROM bills
        WHERE id = ?
        """,
        [bill_id],
    ).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bill not found")
    return _row_to_bill(row)


def create_bill(conn: duckdb.DuckDBPyConnection, bill: BillCreate) -> Bill:
    bill_id = uuid4()
    conn.execute(
        """
        INSERT INTO bills (
            id, vendor_id, vendor_name, amount, currency, due_date, bill_ref,
            category, status, approved_by, approved_at, paid_at, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', NULL, NULL, NULL, ?)
        """,
        [
            bill_id,
            bill.vendor_id,
            bill.vendor_name,
            bill.amount,
            bill.currency,
            bill.due_date,
            bill.bill_ref,
            bill.category,
            utcnow(),
        ],
    )
    audit_service.log(
        conn,
        entity_type="bill",
        entity_id=bill_id,
        action="CREATE",
        performed_by="system",
        field_name="status",
        new_value="PENDING",
        reason=f"AP bill created for vendor {bill.vendor_id}",
    )
    return _get_bill(conn, bill_id)


def list_bills(conn: duckdb.DuckDBPyConnection, offset: int = 0, limit: int = 100) -> list[Bill]:
    rows = conn.execute(
        """
        SELECT id, vendor_id, vendor_name, amount, currency, due_date, bill_ref,
               category, status, approved_by, approved_at, paid_at
        FROM bills
        ORDER BY due_date ASC, bill_ref ASC
        LIMIT ? OFFSET ?
        """,
        [limit, offset],
    ).fetchall()
    return [_row_to_bill(row) for row in rows]


def approve_bill(conn: duckdb.DuckDBPyConnection, bill_id: UUID, approver_id: str) -> Bill:
    bill = _get_bill(conn, bill_id)
    if bill.status == "APPROVED":
        return bill
    if bill.status != "PENDING":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only PENDING bills can be approved")

    expense_account_code = _expense_account_for_category(bill.category)
    post_journal_entry(
        conn,
        entry_date=date.today(),
        reference=bill.bill_ref,
        description=f"AP liability recognition for bill {bill.bill_ref}",
        created_by=approver_id,
        currency=bill.currency,
        lines=[
            JournalLineInput(
                account_code=expense_account_code,
                debit=bill.amount,
                memo=f"{bill.category} expense recognized",
            ),
            JournalLineInput(account_code="331", credit=bill.amount, memo="Vendor payable recognized"),
        ],
        auto_post=True,
    )
    conn.execute(
        "UPDATE bills SET status = 'APPROVED', approved_by = ?, approved_at = ? WHERE id = ?",
        [approver_id, utcnow(), bill_id],
    )
    audit_service.log(
        conn,
        entity_type="bill",
        entity_id=bill_id,
        action="APPROVE",
        performed_by=approver_id,
        field_name="status",
        old_value=bill.status,
        new_value="APPROVED",
    )
    return _get_bill(conn, bill_id)


def mark_bill_paid(conn: duckdb.DuckDBPyConnection, bill_id: UUID, paid_by: str) -> Bill:
    bill = _get_bill(conn, bill_id)
    if bill.status == "PAID":
        return bill
    if bill.status != "APPROVED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only APPROVED bills can be paid")

    bank_account_code = _bank_account_for_currency(bill.currency)
    post_journal_entry(
        conn,
        entry_date=date.today(),
        reference=bill.bill_ref,
        description=f"AP payment for bill {bill.bill_ref}",
        created_by=paid_by,
        currency=bill.currency,
        lines=[
            JournalLineInput(account_code="331", debit=bill.amount, memo="Vendor payable cleared"),
            JournalLineInput(
                account_code=bank_account_code,
                credit=bill.amount,
                memo=f"{bill.currency} cash paid",
            ),
        ],
        auto_post=True,
    )

    conn.execute("UPDATE bills SET status = 'PAID', paid_at = ? WHERE id = ?", [utcnow(), bill_id])
    audit_service.log(
        conn,
        entity_type="bill",
        entity_id=bill_id,
        action="UPDATE",
        performed_by=paid_by,
        field_name="status",
        old_value=bill.status,
        new_value="PAID",
        reason=f"Payment ref {bill.bill_ref}",
    )
    return _get_bill(conn, bill_id)


def get_payment_forecast(conn: duckdb.DuckDBPyConnection, days: int = 30) -> PaymentForecast:
    today = date.today()
    until = today + timedelta(days=days)
    rows = conn.execute(
        """
        SELECT due_date, COALESCE(SUM(amount), 0) AS expected_outflow
        FROM bills
        WHERE status IN ('PENDING', 'APPROVED')
          AND due_date BETWEEN ? AND ?
        GROUP BY due_date
        ORDER BY due_date ASC
        """,
        [today, until],
    ).fetchall()
    return PaymentForecast(
        days=days,
        items=[ForecastDay(date=row[0], expected_outflow=row[1]) for row in rows],
    )
