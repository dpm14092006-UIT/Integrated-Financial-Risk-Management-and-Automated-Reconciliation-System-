"""Comprehensive tests for ar_service — Accounts Receivable."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.schemas.finance import InvoiceCreate
from app.services.ar_service import (
    create_invoice,
    get_aging_report,
    get_invoice,
    list_invoices,
    mark_paid,
)

from .conftest import get_account_id


def _make_invoice(
    merchant_id: str = "MRC001",
    amount: Decimal = Decimal("10000000"),
    currency: str = "VND",
    due_date: date | None = None,
) -> InvoiceCreate:
    return InvoiceCreate(
        merchant_id=merchant_id,
        amount=amount,
        currency=currency,
        due_date=due_date or date(2026, 5, 30),
        description="Test invoice",
        line_items=[{"item": "Service fee", "amount": float(amount)}],
    )


class TestCreateInvoice:
    def test_returns_sent_status(self, conn):
        inv = create_invoice(conn, _make_invoice())
        assert inv.status == "SENT"
        assert inv.id is not None

    def test_creates_journal_entry(self, conn):
        inv = create_invoice(conn, _make_invoice())
        entries = conn.execute(
            "SELECT COUNT(*) FROM journal_entries WHERE reference = ?",
            [f"INV-{inv.id}"],
        ).fetchone()
        assert entries[0] >= 1

    def test_journal_entry_balanced(self, conn):
        inv = create_invoice(conn, _make_invoice(amount=Decimal("5000000")))
        row = conn.execute(
            "SELECT id FROM journal_entries WHERE reference = ?",
            [f"INV-{inv.id}"],
        ).fetchone()
        if row:
            totals = conn.execute(
                "SELECT SUM(debit), SUM(credit) FROM journal_lines WHERE entry_id = ?",
                [row[0]],
            ).fetchone()
            assert abs(totals[0] - totals[1]) < 0.01

    def test_audit_trail(self, conn):
        inv = create_invoice(conn, _make_invoice())
        trail = conn.execute(
            "SELECT action FROM audit_trail WHERE entity_type = 'invoice' AND entity_id = ?",
            [str(inv.id)],
        ).fetchall()
        actions = [r[0] for r in trail]
        assert "CREATE" in actions


class TestMarkPaid:
    def test_transitions_to_paid(self, conn):
        inv = create_invoice(conn, _make_invoice())
        paid = mark_paid(conn, inv.id, payment_ref="PAY-001", paid_by="finance@psp.vn")
        assert paid.status == "PAID"
        assert paid.payment_ref == "PAY-001"
        assert paid.paid_at is not None

    def test_creates_journal_entry(self, conn):
        inv = create_invoice(conn, _make_invoice())
        je_count_before = conn.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
        mark_paid(conn, inv.id, payment_ref="PAY-002", paid_by="finance@psp.vn")
        je_count_after = conn.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
        assert je_count_after > je_count_before

    def test_vnd_uses_1121(self, conn):
        inv = create_invoice(conn, _make_invoice(currency="VND"))
        mark_paid(conn, inv.id, payment_ref="PAY-VND", paid_by="finance@psp.vn")
        acct_1121 = get_account_id(conn, "1121")
        dr_lines = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = ? AND jl.account_id = ? AND jl.debit > 0""",
            ["PAY-VND", acct_1121],
        ).fetchone()
        assert dr_lines[0] >= 1

    def test_usd_uses_1122(self, conn):
        inv = create_invoice(conn, _make_invoice(currency="USD"))
        mark_paid(conn, inv.id, payment_ref="PAY-USD", paid_by="finance@psp.vn")
        acct_1122 = get_account_id(conn, "1122")
        dr_lines = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = ? AND jl.account_id = ? AND jl.debit > 0""",
            ["PAY-USD", acct_1122],
        ).fetchone()
        assert dr_lines[0] >= 1

    def test_usdt_uses_1123(self, conn):
        inv = create_invoice(conn, _make_invoice(currency="USDT"))
        mark_paid(conn, inv.id, payment_ref="PAY-USDT", paid_by="finance@psp.vn")
        acct_1123 = get_account_id(conn, "1123")
        dr_lines = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = ? AND jl.account_id = ? AND jl.debit > 0""",
            ["PAY-USDT", acct_1123],
        ).fetchone()
        assert dr_lines[0] >= 1

    def test_unsupported_currency_fails(self, conn):
        inv = create_invoice(conn, _make_invoice(currency="VND"))
        conn.execute("UPDATE invoices SET currency = 'EUR' WHERE id = ?", [inv.id])
        with pytest.raises(HTTPException) as exc_info:
            mark_paid(conn, inv.id, payment_ref="PAY-EUR", paid_by="finance@psp.vn")
        assert exc_info.value.status_code == 422

    def test_already_paid_idempotent(self, conn):
        inv = create_invoice(conn, _make_invoice())
        mark_paid(conn, inv.id, payment_ref="PAY-FIRST", paid_by="finance@psp.vn")
        result = mark_paid(conn, inv.id, payment_ref="PAY-SECOND", paid_by="finance@psp.vn")
        assert result.status == "PAID"

    def test_void_status_fails(self, conn):
        inv = create_invoice(conn, _make_invoice())
        conn.execute("UPDATE invoices SET status = 'VOID' WHERE id = ?", [inv.id])
        with pytest.raises(HTTPException) as exc_info:
            mark_paid(conn, inv.id, payment_ref="PAY-VOID", paid_by="finance@psp.vn")
        assert exc_info.value.status_code == 409


class TestListAndGet:
    def test_list_invoices(self, conn):
        create_invoice(conn, _make_invoice())
        invoices = list_invoices(conn)
        assert len(invoices) >= 1

    def test_get_invoice_by_id(self, conn):
        inv = create_invoice(conn, _make_invoice())
        found = get_invoice(conn, inv.id)
        assert found.id == inv.id

    def test_get_invoice_not_found(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            get_invoice(conn, uuid4())
        assert exc_info.value.status_code == 404


class TestAgingReport:
    def test_aging_buckets(self, conn):
        create_invoice(conn, _make_invoice(due_date=date(2026, 3, 1)))
        report = get_aging_report(conn, as_of=date(2026, 5, 15))
        assert any(b.label == ">90" and b.count >= 1 for b in report.buckets) or \
               any(b.label == "61-90" and b.count >= 1 for b in report.buckets)

    def test_current_bucket(self, conn):
        create_invoice(conn, _make_invoice(due_date=date(2026, 6, 15)))
        report = get_aging_report(conn, as_of=date(2026, 5, 15))
        current = next(b for b in report.buckets if b.label == "Current")
        assert current.count >= 1

    def test_excludes_paid(self, conn):
        inv = create_invoice(conn, _make_invoice(due_date=date(2026, 6, 15)))
        mark_paid(conn, inv.id, payment_ref="AGING-PAY", paid_by="finance@psp.vn")
        report = get_aging_report(conn, as_of=date(2026, 5, 15))
        total_count = sum(b.count for b in report.buckets)
        unpaid = conn.execute(
            "SELECT COUNT(*) FROM invoices WHERE status != 'PAID'"
        ).fetchone()[0]
        assert total_count == unpaid
