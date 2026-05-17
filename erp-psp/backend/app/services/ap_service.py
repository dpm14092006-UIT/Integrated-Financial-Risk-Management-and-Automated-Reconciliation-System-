from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import duckdb
from fastapi import HTTPException, status

from app.schemas.finance import Bill, BillCreate, ForecastDay, PaymentForecast
from app.services import audit_service
from app.services.ledger_service import VIRTUAL_BANK_ACCOUNTS, JournalLineInput, post_journal_entry
from app.services.pre_screening_service import get_approval_level
from app.services.subledger_service import OpenItemCreate, clear_open_item, create_open_item, get_open_item_for_source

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


def _ensure_ap_approval_role(approval_level: str, approver_role: str | None) -> None:
    if not approver_role:
        return
    role = approver_role.upper()
    if role == "ADMIN":
        return
    allowed = {
        "AUTO": {"CHIEF_ACCOUNTANT", "CFO"},
        "ACCOUNTANT": {"CHIEF_ACCOUNTANT", "CFO"},
        "CHIEF_ACCOUNTANT": {"CHIEF_ACCOUNTANT", "CFO"},
        "CFO": {"CFO"},
    }
    if role not in allowed.get(approval_level.upper(), {"CFO"}):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"SoD violation: AP bill approval level {approval_level} is not allowed for role {role}",
        )


def _ensure_ap_payment_role(approval_level: str, payer_role: str | None) -> None:
    if not payer_role:
        return
    role = payer_role.upper()
    if role == "ADMIN":
        return
    allowed = {
        "AUTO": {"FINANCE", "CHIEF_ACCOUNTANT", "CFO"},
        "ACCOUNTANT": {"FINANCE", "CHIEF_ACCOUNTANT", "CFO"},
        "CHIEF_ACCOUNTANT": {"CHIEF_ACCOUNTANT", "CFO"},
        "CFO": {"CFO"},
    }
    if role not in allowed.get(approval_level.upper(), {"CFO"}):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"SoD violation: AP payment level {approval_level} is not allowed for role {role}",
        )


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
        created_by=row[9],
        approved_by=row[10],
        approved_at=row[11],
        paid_by=row[12],
        paid_at=row[13],
    )


def _get_bill(conn: duckdb.DuckDBPyConnection, bill_id: UUID) -> Bill:
    row = conn.execute(
        """
        SELECT id, vendor_id, vendor_name, amount, currency, due_date, bill_ref,
               category, status, created_by, approved_by, approved_at, paid_by, paid_at
        FROM bills
        WHERE id = ?
        """,
        [bill_id],
    ).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bill not found")
    return _row_to_bill(row)


def _insert_bill(
    conn: duckdb.DuckDBPyConnection,
    bill_id: UUID,
    bill: BillCreate,
    created_at: datetime,
    bill_status: str,
    created_by: str,
) -> None:
    conn.execute(
        """
        INSERT INTO bills (
            id, vendor_id, vendor_name, amount, currency, due_date, bill_ref,
            category, status, approved_by, approved_at, paid_at, created_at, created_by
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)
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
            bill_status,
            created_at,
            created_by,
        ],
    )


def _normalize_bill_status(status: str | None, *, approved_by: str | None = None) -> str:
    normalized = (status or "DRAFT").upper()
    if normalized == "PENDING":
        return "APPROVED" if approved_by else "DRAFT"
    if normalized == "VOID":
        return "CANCELLED"
    return normalized


def create_bill(conn: duckdb.DuckDBPyConnection, bill: BillCreate, *, created_by: str = "system") -> Bill:
    # Validate vendor FK against vendor_master (application-enforced; DuckDB has no FK)
    _validate_vendor(conn, bill.vendor_id)
    bill_id = uuid4()
    bill_status = "DRAFT"
    created_at = utcnow()
    _insert_bill(conn, bill_id, bill, created_at, bill_status, created_by)
    audit_service.log(
        conn,
        entity_type="bill",
        entity_id=bill_id,
        action="CREATE",
        performed_by=created_by,
        field_name="status",
        new_value=bill_status,
        reason=f"AP bill created for vendor {bill.vendor_id}",
    )
    return _get_bill(conn, bill_id)


def _validate_vendor(conn: duckdb.DuckDBPyConnection, vendor_id: str) -> None:
    """Ensure vendor exists in master and is active."""
    row = conn.execute(
        "SELECT is_active FROM vendor_master WHERE vendor_id = ?",
        [vendor_id],
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=f"Vendor {vendor_id} không tồn tại trong vendor_master",
        )
    if not row[0]:
        raise HTTPException(
            status_code=409,
            detail=f"Vendor {vendor_id} đã bị vô hiệu hóa",
        )


def list_bills(conn: duckdb.DuckDBPyConnection, offset: int = 0, limit: int = 100) -> list[Bill]:
    rows = conn.execute(
        """
        SELECT id, vendor_id, vendor_name, amount, currency, due_date, bill_ref,
               category, status, created_by, approved_by, approved_at, paid_by, paid_at
        FROM bills
        ORDER BY due_date ASC, bill_ref ASC
        LIMIT ? OFFSET ?
        """,
        [limit, offset],
    ).fetchall()
    return [_row_to_bill(row) for row in rows]


def approve_bill(conn: duckdb.DuckDBPyConnection, bill_id: UUID, approver_id: str, *, approver_role: str | None = None) -> Bill:
    bill = _get_bill(conn, bill_id)
    current_status = _normalize_bill_status(bill.status, approved_by=bill.approved_by)
    if current_status in {"APPROVED", "POSTED"}:
        return bill
    if current_status != "DRAFT":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only DRAFT bills can be approved")
    if bill.created_by and approver_id == bill.created_by:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Maker-checker violation: bill creator cannot approve the bill")

    approval_level = get_approval_level(conn, entity_type="BILL_PAYMENT", amount=bill.amount, currency=bill.currency)
    _ensure_ap_approval_role(approval_level, approver_role)

    expense_account_code = _expense_account_for_category(bill.category)
    journal = post_journal_entry(
        conn,
        entry_date=date.today(),
        reference=bill.bill_ref,
        description=f"AP liability recognition for bill {bill.bill_ref}",
        created_by=approver_id,
        currency=bill.currency,
        document_type="KR",
        lines=[
            JournalLineInput(
                account_code=expense_account_code,
                debit=bill.amount,
                memo=f"{bill.category} expense recognized",
                source_document_type="bill",
                source_document_id=bill_id,
            ),
            JournalLineInput(account_code="331", credit=bill.amount, memo="Vendor payable recognized", source_document_type="bill", source_document_id=bill_id),
        ],
        auto_post=True,
    )
    create_open_item(
        conn,
        OpenItemCreate(
            party_type="VENDOR",
            party_id=bill.vendor_id,
            source_document_type="bill",
            source_document_id=bill_id,
            document_number=journal.document_number,
            amount=bill.amount,
            currency=bill.currency,
            baseline_date=date.today(),
            due_date=bill.due_date,
            payment_term="NET30",
            normal_balance="CREDIT",
        ),
    )
    posted_status = "POSTED"
    conn.execute(
        "UPDATE bills SET status = ?, approved_by = ?, approved_at = ? WHERE id = ?",
        [posted_status, approver_id, utcnow(), bill_id],
    )
    audit_service.log(
        conn,
        entity_type="bill",
        entity_id=bill_id,
        action="APPROVE",
        performed_by=approver_id,
        field_name="status",
        old_value=current_status,
        new_value=posted_status,
    )
    return _get_bill(conn, bill_id)


def mark_bill_paid(
    conn: duckdb.DuckDBPyConnection,
    bill_id: UUID,
    paid_by: str,
    *,
    payer_role: str | None = None,
    amount: Decimal | None = None,
    clearing_type: str = "FULL",
) -> Bill:
    bill = _get_bill(conn, bill_id)
    current_status = _normalize_bill_status(bill.status, approved_by=bill.approved_by)
    if current_status == "PAID":
        return bill
    if current_status == "CANCELLED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cancelled bills cannot be paid")
    if current_status not in {"POSTED", "PARTIAL"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only POSTED bills can be paid")
    open_item = get_open_item_for_source(conn, "bill", bill_id)
    payment_amount = Decimal(str(amount if amount is not None else open_item["open_amount"]))
    if clearing_type.upper() == "FULL" and payment_amount != Decimal(str(open_item["open_amount"])):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="FULL clearing requires full amount")
    approval_level = get_approval_level(conn, entity_type="BILL_PAYMENT", amount=payment_amount, currency=bill.currency)
    _ensure_ap_payment_role(approval_level, payer_role)
    if approval_level in {"CHIEF_ACCOUNTANT", "CFO"} and bill.created_by and paid_by == bill.created_by:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="SoD violation: bill creator cannot release high-value payment")

    bank_account_code = _bank_account_for_currency(bill.currency)
    journal = post_journal_entry(
        conn,
        entry_date=date.today(),
        reference=bill.bill_ref,
        description=f"AP payment for bill {bill.bill_ref}",
        created_by=paid_by,
        currency=bill.currency,
        document_type="KZ",
        lines=[
            JournalLineInput(account_code="331", debit=payment_amount, memo="Vendor payable cleared", source_document_type="bill", source_document_id=bill_id),
            JournalLineInput(
                account_code=bank_account_code,
                credit=payment_amount,
                memo=f"{bill.currency} cash paid",
                source_document_type="bill",
                source_document_id=bill_id,
            ),
        ],
        auto_post=True,
    )

    clearing = clear_open_item(
        conn,
        open_item_id=UUID(open_item["id"]),
        amount=payment_amount,
        clearing_type=clearing_type,
        currency=bill.currency,
        created_by=paid_by,
        payment_document_number=journal.document_number,
    )
    new_status = "PAID" if clearing["status"] == "CLEARED" else "PARTIAL"
    conn.execute("UPDATE bills SET status = ?, paid_by = ?, paid_at = ? WHERE id = ?", [new_status, paid_by, utcnow(), bill_id])
    audit_service.log(
        conn,
        entity_type="bill",
        entity_id=bill_id,
        action="UPDATE",
        performed_by=paid_by,
        field_name="status",
        old_value=current_status,
        new_value=new_status,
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
        WHERE status IN ('DRAFT', 'APPROVED', 'POSTED', 'PARTIAL')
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
