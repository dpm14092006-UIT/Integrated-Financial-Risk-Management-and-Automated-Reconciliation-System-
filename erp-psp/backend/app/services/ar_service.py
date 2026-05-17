import json
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import duckdb
from fastapi import HTTPException, status

from app.schemas.finance import AgingBucket, AgingReport, Invoice, InvoiceCreate
from app.services import audit_service
from app.services.ledger_service import VIRTUAL_BANK_ACCOUNTS, JournalLineInput, post_journal_entry


def _bank_account_for_currency(currency: str) -> str:
    """Return the virtual bank account code for *currency*.

    Fix: AR mark_paid was hardcoded to account 1121 (VCB VND).  Invoices can be
    denominated in VND, USD, or USDT; we must debit the matching bank account.
    """
    try:
        return VIRTUAL_BANK_ACCOUNTS[currency.upper()]
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported invoice currency: {currency}",
        ) from exc


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _row_to_invoice(row) -> Invoice:
    return Invoice(
        id=row[0],
        merchant_id=row[1],
        amount=row[2],
        currency=row[3],
        due_date=row[4],
        description=row[5],
        line_items=json.loads(row[6] or "[]"),
        status=row[7],
        payment_ref=row[8],
        paid_at=row[9],
        created_at=row[10],
    )


def _get_invoice(conn: duckdb.DuckDBPyConnection, invoice_id: UUID) -> Invoice:
    row = conn.execute(
        """
        SELECT id, merchant_id, amount, currency, due_date, description, line_items,
               status, payment_ref, paid_at, created_at
        FROM invoices
        WHERE id = ?
        """,
        [invoice_id],
    ).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return _row_to_invoice(row)


def _insert_invoice(
    conn: duckdb.DuckDBPyConnection,
    invoice_id: UUID,
    invoice: InvoiceCreate,
    created_at: datetime,
    invoice_status: str,
    ) -> None:
    conn.execute(
        """
        INSERT INTO invoices (
            id, merchant_id, amount, currency, due_date, description, line_items,
            status, payment_ref, paid_at, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)
        """,
        [
            invoice_id,
            invoice.merchant_id,
            invoice.amount,
            invoice.currency,
            invoice.due_date,
            invoice.description,
            json.dumps(invoice.line_items, default=str),
            invoice_status,
            created_at,
        ],
    )


def _normalize_invoice_status(status: str | None) -> str:
    normalized = (status or "DRAFT").upper()
    if normalized == "SENT":
        return "POSTED"
    if normalized == "VOID":
        return "CANCELLED"
    return normalized


def create_invoice(conn: duckdb.DuckDBPyConnection, invoice: InvoiceCreate) -> Invoice:
    invoice_id = uuid4()
    now = utcnow()
    invoice_status = "POSTED"
    _insert_invoice(conn, invoice_id, invoice, now, invoice_status)
    post_journal_entry(
        conn,
        entry_date=date.today(),
        reference=f"INV-{invoice_id}",
        description=f"AR invoice issued for merchant {invoice.merchant_id}",
        created_by="system",
        currency=invoice.currency,
        lines=[
            JournalLineInput(account_code="131", debit=invoice.amount, memo="Merchant receivable recognized", source_document_type="invoice", source_document_id=invoice_id),
            JournalLineInput(account_code="511", credit=invoice.amount, memo="Fee revenue recognized", source_document_type="invoice", source_document_id=invoice_id),
        ],
        auto_post=True,
    )
    audit_service.log(
        conn,
        entity_type="invoice",
        entity_id=invoice_id,
        action="CREATE",
        performed_by="system",
        field_name="status",
        new_value=invoice_status,
        reason=f"AR invoice created for merchant {invoice.merchant_id}",
    )
    return _get_invoice(conn, invoice_id)


def list_invoices(conn: duckdb.DuckDBPyConnection, offset: int = 0, limit: int = 100) -> list[Invoice]:
    rows = conn.execute(
        """
        SELECT id, merchant_id, amount, currency, due_date, description, line_items,
               status, payment_ref, paid_at, created_at
        FROM invoices
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
        """,
        [limit, offset],
    ).fetchall()
    return [_row_to_invoice(row) for row in rows]


def get_invoice(conn: duckdb.DuckDBPyConnection, invoice_id: UUID) -> Invoice:
    return _get_invoice(conn, invoice_id)


def mark_paid(conn: duckdb.DuckDBPyConnection, invoice_id: UUID, payment_ref: str, paid_by: str) -> Invoice:
    invoice = _get_invoice(conn, invoice_id)
    current_status = _normalize_invoice_status(invoice.status)
    if current_status == "PAID":
        return invoice
    if current_status in {"CANCELLED"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cancelled invoices cannot be paid")
    if current_status not in {"POSTED", "OVERDUE", "PARTIAL"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invoice cannot be marked paid in its current status")

    bank_account_code = _bank_account_for_currency(invoice.currency)
    post_journal_entry(
        conn,
        entry_date=date.today(),
        reference=payment_ref,
        description=f"AR collection for invoice {invoice.id}",
        created_by=paid_by,
        currency=invoice.currency,
        lines=[
            JournalLineInput(
                account_code=bank_account_code,
                debit=invoice.amount,
                memo=f"{invoice.currency} cash received",
                source_document_type="invoice",
                source_document_id=invoice_id,
            ),
            JournalLineInput(account_code="131", credit=invoice.amount, memo="Merchant receivable cleared", source_document_type="invoice", source_document_id=invoice_id),
        ],
        auto_post=True,
    )

    conn.execute(
        "UPDATE invoices SET status = 'PAID', payment_ref = ?, paid_at = ? WHERE id = ?",
        [payment_ref, utcnow(), invoice_id],
    )
    audit_service.log(
        conn,
        entity_type="invoice",
        entity_id=invoice_id,
        action="UPDATE",
        performed_by=paid_by,
        field_name="status",
        old_value=current_status,
        new_value="PAID",
        reason=f"Payment ref {payment_ref}",
    )
    return _get_invoice(conn, invoice_id)


def get_aging_report(conn: duckdb.DuckDBPyConnection, as_of: date) -> AgingReport:
    rows = conn.execute(
        """
        WITH open_invoices AS (
            SELECT
                CASE
                    WHEN date_diff('day', due_date, CAST(? AS DATE)) <= 30 THEN '0-30'
                    WHEN date_diff('day', due_date, CAST(? AS DATE)) BETWEEN 1 AND 30 THEN '0-30'
                    WHEN date_diff('day', due_date, CAST(? AS DATE)) BETWEEN 31 AND 60 THEN '31-60'
                    WHEN date_diff('day', due_date, CAST(? AS DATE)) BETWEEN 61 AND 90 THEN '61-90'
                    ELSE '90+'
                END AS bucket,
                COUNT(*) AS count,
                COALESCE(SUM(amount), 0) AS total_amount
            FROM invoices
            -- Include all open invoices in aging: DRAFT, POSTED, PARTIAL, OVERDUE
            WHERE status IN ('DRAFT', 'POSTED', 'OVERDUE', 'PARTIAL')
            GROUP BY bucket
        )
        SELECT bucket, count, total_amount FROM open_invoices
        """,
        [as_of, as_of, as_of, as_of],
    ).fetchall()
    by_label = {row[0]: (row[1], row[2]) for row in rows}
    bucket_defs = [
        ("0-30", None, 30),
        ("31-60", 31, 60),
        ("61-90", 61, 90),
        ("90+", 91, None),
    ]
    buckets = [
        AgingBucket(
            label=label,
            min_days=min_days,
            max_days=max_days,
            count=int(by_label.get(label, (0, Decimal("0")))[0]),
            total_amount=by_label.get(label, (0, Decimal("0")))[1],
        )
        for label, min_days, max_days in bucket_defs
    ]
    return AgingReport(as_of=as_of, buckets=buckets)
