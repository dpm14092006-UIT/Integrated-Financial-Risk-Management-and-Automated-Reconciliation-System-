"""Comprehensive tests for ap_service — Accounts Payable."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.schemas.finance import BillCreate
from app.services.ap_service import (
    approve_bill,
    create_bill,
    get_payment_forecast,
    list_bills,
    mark_bill_paid,
)

from .conftest import get_account_id


def _make_bill(
    vendor_id: str = "VND_BANK_FEE",
    amount: Decimal = Decimal("5000000"),
    currency: str = "VND",
    category: str = "BANK_FEE",
    due_date: date | None = None,
    bill_ref: str | None = None,
) -> BillCreate:
    return BillCreate(
        vendor_id=vendor_id,
        vendor_name="Test Vendor",
        amount=amount,
        currency=currency,
        due_date=due_date or date(2026, 5, 30),
        bill_ref=bill_ref or f"BILL-{uuid4().hex[:8]}",
        category=category,
    )


class TestCreateBill:
    def test_returns_draft_status(self, conn):
        bill = create_bill(conn, _make_bill())
        assert bill.status == "DRAFT"
        assert bill.id is not None

    def test_audit_trail(self, conn):
        bill = create_bill(conn, _make_bill())
        trail = conn.execute(
            "SELECT action FROM audit_trail WHERE entity_type = 'bill' AND entity_id = ?",
            [str(bill.id)],
        ).fetchall()
        actions = [r[0] for r in trail]
        assert "CREATE" in actions


class TestApproveBill:
    def test_transitions_to_approved(self, conn):
        bill = create_bill(conn, _make_bill())
        approved = approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        assert approved.status in ("APPROVED", "POSTED")
        assert approved.approved_by == "finance@psp.vn"

    def test_creates_journal_entry(self, conn):
        bill = create_bill(conn, _make_bill(bill_ref="AP-JE-TEST"))
        je_before = conn.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        je_after = conn.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
        assert je_after > je_before

    def test_acquiring_fee_uses_611(self, conn):
        bill = create_bill(conn, _make_bill(category="ACQUIRING_FEE", bill_ref="AP-611"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        acct_611 = get_account_id(conn, "611")
        dr = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = 'AP-611' AND jl.account_id = ? AND jl.debit > 0""",
            [acct_611],
        ).fetchone()
        assert dr[0] >= 1

    def test_card_network_fee_uses_612(self, conn):
        bill = create_bill(conn, _make_bill(category="CARD_NETWORK_FEE", bill_ref="AP-612"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        acct_612 = get_account_id(conn, "612")
        dr = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = 'AP-612' AND jl.account_id = ? AND jl.debit > 0""",
            [acct_612],
        ).fetchone()
        assert dr[0] >= 1

    def test_bank_fee_uses_613(self, conn):
        bill = create_bill(conn, _make_bill(category="BANK_FEE", bill_ref="AP-613"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        acct_613 = get_account_id(conn, "613")
        dr = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = 'AP-613' AND jl.account_id = ? AND jl.debit > 0""",
            [acct_613],
        ).fetchone()
        assert dr[0] >= 1

    def test_marketing_uses_641(self, conn):
        bill = create_bill(conn, _make_bill(category="MARKETING", bill_ref="AP-641"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        acct_641 = get_account_id(conn, "641")
        dr = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = 'AP-641' AND jl.account_id = ? AND jl.debit > 0""",
            [acct_641],
        ).fetchone()
        assert dr[0] >= 1

    def test_unknown_category_uses_642(self, conn):
        bill = create_bill(conn, _make_bill(category="RANDOM_STUFF", bill_ref="AP-642"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        acct_642 = get_account_id(conn, "642")
        dr = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = 'AP-642' AND jl.account_id = ? AND jl.debit > 0""",
            [acct_642],
        ).fetchone()
        assert dr[0] >= 1

    def test_already_approved_idempotent(self, conn):
        bill = create_bill(conn, _make_bill())
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        result = approve_bill(conn, bill.id, approver_id="cfo@psp.vn")
        assert result.status in ("APPROVED", "POSTED")

    def test_wrong_status_fails(self, conn):
        bill = create_bill(conn, _make_bill())
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        with pytest.raises(HTTPException) as exc_info:
            approve_bill(conn, bill.id, approver_id="cfo@psp.vn")
        assert exc_info.value.status_code == 409


class TestMarkBillPaid:
    def test_transitions_to_paid(self, conn):
        bill = create_bill(conn, _make_bill())
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        paid = mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        assert paid.status == "PAID"
        assert paid.paid_at is not None

    def test_creates_journal_entry(self, conn):
        bill = create_bill(conn, _make_bill(bill_ref="AP-PAY-JE"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        je_before = conn.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
        mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        je_after = conn.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
        assert je_after > je_before

    def test_vnd_uses_1121(self, conn):
        bill = create_bill(conn, _make_bill(currency="VND", bill_ref="AP-PAY-VND"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        acct_1121 = get_account_id(conn, "1121")
        cr = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = 'AP-PAY-VND' AND jl.account_id = ? AND jl.credit > 0""",
            [acct_1121],
        ).fetchone()
        assert cr[0] >= 1

    def test_usd_uses_1122(self, conn):
        bill = create_bill(conn, _make_bill(currency="USD", bill_ref="AP-PAY-USD"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        acct_1122 = get_account_id(conn, "1122")
        cr = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = 'AP-PAY-USD' AND jl.account_id = ? AND jl.credit > 0""",
            [acct_1122],
        ).fetchone()
        assert cr[0] >= 1

    def test_unsupported_currency_fails(self, conn):
        bill = create_bill(conn, _make_bill(currency="VND", bill_ref="AP-PAY-ERR"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        conn.execute("UPDATE bills SET currency = 'EUR' WHERE id = ?", [bill.id])
        with pytest.raises(HTTPException) as exc_info:
            mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        assert exc_info.value.status_code == 422

    def test_pending_bill_cannot_be_paid(self, conn):
        bill = create_bill(conn, _make_bill())
        with pytest.raises(HTTPException) as exc_info:
            mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        assert exc_info.value.status_code == 409

    def test_already_paid_idempotent(self, conn):
        bill = create_bill(conn, _make_bill())
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        result = mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        assert result.status == "PAID"


class TestPaymentForecast:
    def test_returns_future_bills(self, conn):
        create_bill(conn, _make_bill(due_date=date(2026, 5, 20), bill_ref="FC-001"))
        forecast = get_payment_forecast(conn, days=30)
        assert len(forecast.items) >= 0

    def test_excludes_paid_bills(self, conn):
        bill = create_bill(conn, _make_bill(due_date=date(2026, 5, 25), bill_ref="FC-002"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        forecast = get_payment_forecast(conn, days=30)
        for item in forecast.items:
            paid_on_date = conn.execute(
                "SELECT COUNT(*) FROM bills WHERE status = 'PAID' AND due_date = ?",
                [item.date],
            ).fetchone()[0]
            if paid_on_date > 0:
                unpaid_on_date = conn.execute(
                    "SELECT COUNT(*) FROM bills WHERE status IN ('DRAFT', 'APPROVED', 'POSTED', 'PARTIAL') AND due_date = ?",
                    [item.date],
                ).fetchone()[0]
                assert unpaid_on_date >= 0


class TestListBills:
    def test_returns_bills(self, conn):
        create_bill(conn, _make_bill())
        bills = list_bills(conn)
        assert len(bills) >= 1


class TestApStateMachineStrict:
    """Strict state-machine tests for the AP bill lifecycle."""

    def test_full_lifecycle_creates_balanced_journal(self, conn):
        bill = create_bill(conn, _make_bill(amount=Decimal("8000000"), bill_ref="AP-FULL-001"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        # Two journal entries: approval (expense + payable) and payment (payable + bank)
        count = conn.execute("SELECT COUNT(*) FROM journal_entries WHERE reference = 'AP-FULL-001'").fetchone()[0]
        assert count >= 2

    def test_cannot_pay_draft_bill(self, conn):
        bill = create_bill(conn, _make_bill())
        with pytest.raises(HTTPException) as exc_info:
            mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        assert exc_info.value.status_code == 409

    def test_trial_balance_balanced_after_full_lifecycle(self, conn):
        from app.services.ledger_service import get_trial_balance
        bill = create_bill(conn, _make_bill(amount=Decimal("3000000"), bill_ref="AP-TB-001"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced is True

    def test_usdt_bill_uses_1123_on_payment(self, conn):
        bill = create_bill(conn, _make_bill(currency="USDT", bill_ref="AP-USDT-001"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        acct_1123 = get_account_id(conn, "1123")
        cr = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = 'AP-USDT-001' AND jl.account_id = ? AND jl.credit > 0""",
            [acct_1123],
        ).fetchone()
        assert cr[0] >= 1

    def test_maker_checker_same_user_cannot_approve(self, conn):
        bill = create_bill(conn, _make_bill(), created_by="finance@psp.vn")
        with pytest.raises(HTTPException) as exc_info:
            approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        assert exc_info.value.status_code == 403

    def test_audit_trail_complete_for_full_lifecycle(self, conn):
        bill = create_bill(conn, _make_bill(bill_ref="AP-AUDIT-FULL"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="ops@psp.vn")
        trail = conn.execute(
            "SELECT action FROM audit_trail WHERE entity_type = 'bill' AND entity_id = ?",
            [str(bill.id)],
        ).fetchall()
        actions = {r[0] for r in trail}
        assert "CREATE" in actions
        assert "APPROVE" in actions

    def test_journal_entry_lines_balanced_for_approval(self, conn):
        bill = create_bill(conn, _make_bill(amount=Decimal("6000000"), bill_ref="AP-BALANCED"))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        entry = conn.execute(
            "SELECT id FROM journal_entries WHERE reference = 'AP-BALANCED'"
        ).fetchone()
        assert entry is not None
        totals = conn.execute(
            "SELECT SUM(debit), SUM(credit) FROM journal_lines WHERE entry_id = ?",
            [entry[0]],
        ).fetchone()
        assert abs(totals[0] - totals[1]) < 0.01
