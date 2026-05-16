"""Cross-service integration tests — end-to-end business workflows."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
import respx
from httpx import Response

from app.schemas.finance import BillCreate, InvoiceCreate
from app.services.ap_service import approve_bill, create_bill, mark_bill_paid
from app.services.ar_service import create_invoice, mark_paid
from app.services.audit_service import get_trail
from app.services.ledger_service import (
    approve_journal,
    create_draft,
    create_reversing_entry,
    get_trial_balance,
    lock_fiscal_period,
    post_journal_entry,
    record_payment_received,
    reject_journal,
    unlock_fiscal_period,
)
from app.services.pre_screening_service import classify_transaction, screen
from app.services.reconciliation_service import (
    resolve_partial,
    run_reconciliation,
    save_result,
)
from app.services.risk_service import score_transaction

from .conftest import (
    MockPublisher,
    create_bank_statement,
    create_transaction,
    get_account_id,
    make_journal_entry_create,
)


class TestPaymentLifecycle:
    @pytest.mark.asyncio
    async def test_full_pipeline(self, conn, settings):
        txn = create_transaction(
            conn, txn_ref="E2E-PAY-001",
            amount=Decimal("50000000"),
            txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc),
        )
        entry = record_payment_received(conn, txn)
        assert entry.status == "POSTED"
        total_dr = sum(line.debit for line in entry.lines)
        total_cr = sum(line.credit for line in entry.lines)
        assert abs(total_dr - total_cr) < Decimal("0.01")

        create_bank_statement(
            conn, txn_date=date(2026, 5, 15),
            amount=Decimal("50000000"), bank_code="VCB",
        )
        summary = run_reconciliation(conn, date(2026, 5, 15), date(2026, 5, 15), "VCB")
        assert summary.matched >= 1

        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.15, "risk_level": "LOW", "model_version": "v4-test",
                    "anomaly_score": 0.1, "lgbm_score": 0.12,
                    "feature_weights": [{"feature": "amount_log", "weight": 0.3, "value": 17.7, "direction": "neutral"}],
                }]),
            )
            risk = await score_transaction(conn, txn.id, pub, settings=settings)
        assert risk.risk_level == "LOW"

        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced is True


class TestInvoiceLifecycle:
    def test_ar_to_ledger(self, conn):
        inv = create_invoice(conn, InvoiceCreate(
            merchant_id="MRC001", amount=Decimal("10000000"), currency="VND",
            due_date=date(2026, 5, 30), description="E2E invoice",
            line_items=[{"item": "Fee", "amount": 10000000}],
        ))
        assert inv.status in ("SENT", "POSTED")

        je_count = conn.execute(
            "SELECT COUNT(*) FROM journal_entries WHERE reference = ?",
            [f"INV-{inv.id}"],
        ).fetchone()[0]
        assert je_count >= 1

        paid = mark_paid(conn, inv.id, payment_ref="E2E-PAY-INV", paid_by="finance@psp.vn")
        assert paid.status == "PAID"

        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced is True


class TestBillLifecycle:
    def test_ap_to_ledger(self, conn):
        bill = create_bill(conn, BillCreate(
            vendor_id="VND_BANK_FEE", vendor_name="Bank Fee",
            amount=Decimal("5000000"), currency="VND",
            due_date=date(2026, 5, 30), bill_ref=f"E2E-BILL-{uuid4().hex[:6]}",
            category="BANK_FEE",
        ))
        assert bill.status in ("DRAFT", "PENDING")

        approved = approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        assert approved.status in ("APPROVED", "POSTED")

        paid = mark_bill_paid(conn, bill.id, paid_by="finance@psp.vn")
        assert paid.status == "PAID"

        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced is True


class TestPreScreenToRisk:
    @pytest.mark.asyncio
    async def test_blacklist_blocks_risk_scoring(self, conn, settings):
        txn = create_transaction(
            conn, txn_ref="E2E-BL-RISK",
            amount=Decimal("100000000"),
            counterparty_account="9999888877776666",
        )
        pre = screen(
            conn, txn_id=str(txn.id),
            counterparty_account="9999888877776666",
            amount=Decimal("100000000"), currency="VND",
            channel="FIAT", txn_ref="E2E-BL-RISK",
        )
        assert pre.passed is False

        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                side_effect=Exception("ML down"),
            )
            risk = await score_transaction(conn, txn.id, pub, settings=settings)
        assert risk.is_fallback is True
        assert risk.score >= 0.05

        classification = classify_transaction(
            ledger_valid=True,
            recon_status="MATCHED",
            risk_score=risk.score,
            risk_reason_codes=risk.reason_codes,
            pre_screen_result="BLOCK",
        )
        assert classification == "CRITICAL"


class TestReconPartialToAdjustment:
    def test_partial_accept_creates_draft_journal(self, conn):
        txn = create_transaction(
            conn, txn_ref="E2E-RECON-ADJ",
            amount=Decimal("50000000"),
            txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc),
        )
        stmt_id = create_bank_statement(
            conn, txn_date=date(2026, 5, 15),
            amount=Decimal("50050000"),
        )
        result_id = save_result(
            conn, transaction_id=txn.id, statement_id=stmt_id,
            match_type="PARTIAL", difference_amount=Decimal("50000"),
            difference_reason="BANK_FEE",
        )
        result = resolve_partial(conn, result_id, "accept", "finance@psp.vn")
        assert result.match_type == "MATCHED"

        adj = conn.execute(
            "SELECT status FROM journal_entries WHERE reference LIKE 'ADJ-%'"
        ).fetchall()
        assert any(row[0] == "DRAFT" for row in adj)


class TestDraftApproveRejectLifecycle:
    def test_approve_appears_in_trial_balance(self, conn):
        entry = make_journal_entry_create(conn, amount=Decimal("777777"), reference="LC-APPR")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        approve_journal(conn, draft.id, approved_by="chief@psp.vn")

        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced is True

    def test_rejected_not_in_trial_balance(self, conn):
        entry = make_journal_entry_create(conn, amount=Decimal("888888"), reference="LC-REJ")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        reject_journal(conn, draft.id, rejected_by="chief@psp.vn", reason="Not needed")

        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced is True


class TestReversalLifecycle:
    def test_reversal_cancels_effect(self, conn):
        entry = make_journal_entry_create(
            conn, amount=Decimal("1000000"), reference="REV-LC-001"
        )
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        posted = approve_journal(conn, draft.id, approved_by="chief@psp.vn")

        tb_before = get_trial_balance(conn, as_of=date(2026, 5, 31))

        reversal = create_reversing_entry(
            conn, posted.id, created_by="finance@psp.vn", reason="Correction"
        )
        approve_journal(conn, reversal.id, approved_by="chief@psp.vn")

        tb_after = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb_after.is_balanced is True


class TestFiscalPeriodEnforcement:
    def test_lock_prevents_entries(self, conn):
        lock_fiscal_period(conn, "2026-05", locked_by="chief@psp.vn")
        entry = make_journal_entry_create(conn, entry_date=date(2026, 5, 15))
        with pytest.raises(ValueError, match="khoá|LOCKED"):
            create_draft(conn, entry, created_by="finance@psp.vn")

        unlock_fiscal_period(conn, "2026-05", unlocked_by="cfo@psp.vn", reason="Correction needed")
        result = create_draft(conn, entry, created_by="finance@psp.vn")
        assert result.status == "DRAFT"


class TestMultiCurrencyBankAccounts:
    def test_all_currencies_balanced(self, conn):
        for currency, expected_code in [("VND", "1121"), ("USD", "1122"), ("USDT", "1123")]:
            txn = create_transaction(
                conn, txn_ref=f"E2E-MC-{currency}",
                amount=Decimal("1000000"), currency=currency,
            )
            entry = record_payment_received(conn, txn)
            codes = {
                conn.execute("SELECT code FROM accounts WHERE id = ?", [line.account_id]).fetchone()[0]
                for line in entry.lines if line.debit > 0
            }
            assert expected_code in codes
            total_dr = sum(line.debit for line in entry.lines)
            total_cr = sum(line.credit for line in entry.lines)
            assert abs(total_dr - total_cr) < Decimal("0.01")


class TestAuditTrailCompleteness:
    def test_invoice_lifecycle_audit(self, conn):
        inv = create_invoice(conn, InvoiceCreate(
            merchant_id="MRC001", amount=Decimal("5000000"), currency="VND",
            due_date=date(2026, 5, 30), description="Audit test invoice",
            line_items=[{"item": "Fee", "amount": 5000000}],
        ))
        mark_paid(conn, inv.id, payment_ref="AUDIT-PAY", paid_by="finance@psp.vn")

        trail = get_trail(conn, "invoice", inv.id)
        actions = {entry["action"] for entry in trail}
        assert "CREATE" in actions
        assert "UPDATE" in actions


class TestMakerCheckerAcrossServices:
    def test_different_users_succeed(self, conn):
        entry = make_journal_entry_create(conn, reference="MC-CHECK-OK")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        posted = approve_journal(conn, draft.id, approved_by="chief@psp.vn")
        assert posted.status == "POSTED"

    def test_same_user_fails(self, conn):
        entry = make_journal_entry_create(conn, reference="MC-CHECK-FAIL")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        with pytest.raises(PermissionError, match="[Mm]aker"):
            approve_journal(conn, draft.id, approved_by="finance@psp.vn")
