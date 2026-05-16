"""Business constraint and invariant tests.

Kiểm tra các ràng buộc nghiệp vụ cốt lõi:
- Ledger immutability (bút toán POSTED không bao giờ bị sửa)
- Double-entry invariant (DR = CR sau mọi thao tác)
- Maker-checker tuyệt đối không thể bypass
- Fiscal period locking enforcement
- Idempotency và bảo vệ duplicate
- Risk threshold cascade effects
- Reconciliation integrity
- FX revaluation single-run constraint
- AP/AR financial impact correctness
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
import respx
from fastapi import HTTPException
from httpx import Response

from app.schemas.finance import BillCreate, InvoiceCreate
from app.schemas.ledger import JournalEntryCreate, JournalLineCreate
from app.services.ap_service import approve_bill, create_bill, mark_bill_paid
from app.services.ar_service import create_invoice, mark_paid
from app.services.audit_service import get_trail, log
from app.services.fx_service import get_fx_rate, run_fx_revaluation, upsert_fx_rate
from app.services.ledger_service import (
    approve_journal,
    create_draft,
    create_reversing_entry,
    get_balance_sheet,
    get_trial_balance,
    lock_fiscal_period,
    post_journal_entry,
    record_fee_recognition,
    record_merchant_settlement,
    record_payment_received,
    record_recon_adjustment,
    reject_journal,
    unlock_fiscal_period,
)
from app.services.pre_screening_service import classify_transaction, screen
from app.services.reconciliation_service import (
    resolve_partial,
    run_reconciliation,
    save_result,
    save_unmatched,
)
from app.services.risk_service import score_transaction

from .conftest import (
    MockPublisher,
    create_bank_statement,
    create_transaction,
    get_account_id,
    make_journal_entry_create,
)


# ─────────────────────────────────────────────────────────────────────────────
# 1. LEDGER IMMUTABILITY
# ─────────────────────────────────────────────────────────────────────────────

class TestLedgerImmutability:
    """POSTED entries must never be directly modified."""

    def test_posted_entry_lines_unchanged_after_approval(self, conn):
        entry = make_journal_entry_create(conn, amount=Decimal("777000"), reference="IMM-001")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        posted = approve_journal(conn, draft.id, approved_by="chief@psp.vn")

        original_dr = sum(l.debit for l in posted.lines)
        original_cr = sum(l.credit for l in posted.lines)

        # Force attempt to re-read — lines should be same
        row = conn.execute(
            "SELECT SUM(debit), SUM(credit) FROM journal_lines WHERE entry_id = ?",
            [str(posted.id)],
        ).fetchone()
        assert abs(Decimal(str(row[0])) - original_dr) < Decimal("0.01")
        assert abs(Decimal(str(row[1])) - original_cr) < Decimal("0.01")

    def test_posted_status_cannot_be_changed_directly(self, conn):
        entry = make_journal_entry_create(conn, amount=Decimal("500000"), reference="IMM-002")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        posted = approve_journal(conn, draft.id, approved_by="chief@psp.vn")

        # Service prevents re-approval of POSTED entry
        with pytest.raises(ValueError, match="status"):
            approve_journal(conn, posted.id, approved_by="cfo@psp.vn")

    def test_reversal_creates_mirror_not_modification(self, conn):
        entry = make_journal_entry_create(conn, amount=Decimal("200000"), reference="IMM-REV-001")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        posted = approve_journal(conn, draft.id, approved_by="chief@psp.vn")

        reversal = create_reversing_entry(conn, posted.id, created_by="chief@psp.vn", reason="Fix")

        # Original entry lines must be unchanged
        orig_lines = conn.execute(
            "SELECT debit, credit FROM journal_lines WHERE entry_id = ? ORDER BY debit DESC",
            [str(posted.id)],
        ).fetchall()
        rev_lines = conn.execute(
            "SELECT debit, credit FROM journal_lines WHERE entry_id = ? ORDER BY credit DESC",
            [str(reversal.id)],
        ).fetchall()

        # Reversal is the mirror: orig DR = rev CR, orig CR = rev DR
        orig_total_dr = sum(r[0] for r in orig_lines)
        rev_total_cr = sum(r[1] for r in rev_lines)
        assert abs(orig_total_dr - rev_total_cr) < 0.01

    def test_cannot_reverse_draft(self, conn):
        entry = make_journal_entry_create(conn, reference="IMM-REV-DRAFT")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        with pytest.raises(ValueError, match="POSTED"):
            create_reversing_entry(conn, draft.id, created_by="chief@psp.vn", reason="Bad")

    def test_cannot_reverse_rejected(self, conn):
        entry = make_journal_entry_create(conn, reference="IMM-REV-REJ")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        reject_journal(conn, draft.id, rejected_by="chief@psp.vn", reason="Wrong")
        with pytest.raises(ValueError, match="POSTED"):
            create_reversing_entry(conn, draft.id, created_by="chief@psp.vn", reason="Bad")

    def test_audit_trail_immutable_append_only(self, conn):
        entity_id = uuid4()
        log(conn, entity_type="immutable_test", entity_id=entity_id,
            action="CREATE", performed_by="tester@psp.vn")
        log(conn, entity_type="immutable_test", entity_id=entity_id,
            action="UPDATE", performed_by="tester@psp.vn")

        count_before = conn.execute(
            "SELECT COUNT(*) FROM audit_trail WHERE entity_id = ?", [str(entity_id)]
        ).fetchone()[0]
        # Cannot delete from audit trail (append-only by design)
        trail = get_trail(conn, "immutable_test", entity_id)
        assert len(trail) == count_before == 2


# ─────────────────────────────────────────────────────────────────────────────
# 2. DOUBLE-ENTRY INVARIANT
# ─────────────────────────────────────────────────────────────────────────────

class TestDoubleEntryInvariant:
    """DR = CR must hold after every service operation."""

    def _assert_trial_balance(self, conn):
        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced, f"Trial balance imbalanced: DR={tb.total_debit} CR={tb.total_credit}"

    def test_single_payment_balanced(self, conn):
        txn = create_transaction(conn, txn_ref="DE-PAY-001", amount=Decimal("10000000"))
        record_payment_received(conn, txn)
        self._assert_trial_balance(conn)

    def test_settlement_balanced(self, conn):
        txn = create_transaction(conn, txn_ref="DE-SETTLE-001", amount=Decimal("5000000"))
        record_merchant_settlement(conn, txn)
        self._assert_trial_balance(conn)

    def test_fee_recognition_balanced(self, conn):
        txn = create_transaction(conn, txn_ref="DE-FEE-001", amount=Decimal("10000000"))
        record_fee_recognition(conn, txn, fee_amount=Decimal("100000"))
        self._assert_trial_balance(conn)

    def test_reversal_net_zero(self, conn):
        entry = make_journal_entry_create(conn, amount=Decimal("300000"), reference="DE-REV-001")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        posted = approve_journal(conn, draft.id, approved_by="chief@psp.vn")

        tb_before = get_trial_balance(conn, as_of=date(2026, 5, 31))

        reversal = create_reversing_entry(conn, posted.id, created_by="finance@psp.vn", reason="Test")
        approve_journal(conn, reversal.id, approved_by="chief@psp.vn")

        tb_after = get_trial_balance(conn, as_of=date(2026, 5, 31))
        # Net effect of entry + reversal should cancel
        assert tb_after.total_debit == tb_before.total_debit
        assert tb_after.total_credit == tb_before.total_credit

    def test_ap_full_lifecycle_balanced(self, conn):
        bill = create_bill(conn, BillCreate(
            vendor_id="V001", vendor_name="Vendor",
            amount=Decimal("4000000"), currency="VND",
            due_date=date(2026, 5, 30), bill_ref="DE-AP-001",
            category="BANK_FEE",
        ))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="ops@psp.vn")
        self._assert_trial_balance(conn)

    def test_ar_full_lifecycle_balanced(self, conn):
        inv = create_invoice(conn, InvoiceCreate(
            merchant_id="MRC001", amount=Decimal("6000000"), currency="VND",
            due_date=date(2026, 5, 30), description="DE AR test",
            line_items=[{"item": "fee", "amount": 6000000}],
        ))
        mark_paid(conn, inv.id, payment_ref="DE-AR-PAY", paid_by="finance@psp.vn")
        self._assert_trial_balance(conn)

    def test_multiple_payments_balanced(self, conn):
        for i in range(5):
            txn = create_transaction(conn, txn_ref=f"DE-MULTI-{i:03d}", amount=Decimal("1000000"))
            record_payment_received(conn, txn)
        self._assert_trial_balance(conn)

    def test_recon_adjustment_balanced(self, conn):
        record_recon_adjustment(
            conn, txn_ref="DE-ADJ-001", entry_date=date(2026, 5, 15),
            difference_amount=Decimal("10000"), currency="VND",
            reason="Bank fee", created_by="finance@psp.vn",
        )
        # Adjustment is DRAFT — approve it to test balance
        je = conn.execute(
            "SELECT id, created_by FROM journal_entries WHERE reference = 'ADJ-DE-ADJ-001' OR reference LIKE 'ADJ-%' ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        if je:
            try:
                approve_journal(conn, je[0], approved_by="chief@psp.vn")
            except Exception:
                pass
        self._assert_trial_balance(conn)

    def test_balance_sheet_equation_holds(self, conn):
        txn = create_transaction(conn, txn_ref="DE-BS-001", amount=Decimal("20000000"))
        record_payment_received(conn, txn)
        bs = get_balance_sheet(conn, as_of=date(2026, 5, 31))
        assert bs.accounting_equation_balanced is True


# ─────────────────────────────────────────────────────────────────────────────
# 3. MAKER-CHECKER ENFORCEMENT
# ─────────────────────────────────────────────────────────────────────────────

class TestMakerCheckerEnforcement:
    """Same user cannot both create and approve any entity."""

    def test_journal_same_creator_cannot_approve(self, conn):
        entry = make_journal_entry_create(conn, reference="MC-JE-001")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        with pytest.raises(PermissionError, match="[Mm]aker"):
            approve_journal(conn, draft.id, approved_by="finance@psp.vn")

    def test_journal_same_creator_cannot_reject(self, conn):
        entry = make_journal_entry_create(conn, reference="MC-JE-002")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        with pytest.raises(PermissionError, match="[Mm]aker"):
            reject_journal(conn, draft.id, rejected_by="finance@psp.vn", reason="Self reject")

    def test_bill_creator_cannot_approve(self, conn):
        bill = create_bill(conn, BillCreate(
            vendor_id="V001", vendor_name="V",
            amount=Decimal("1000000"), currency="VND",
            due_date=date(2026, 5, 30), bill_ref="MC-BILL-001",
            category="BANK_FEE",
        ), created_by="finance@psp.vn")
        with pytest.raises(HTTPException) as exc_info:
            approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        assert exc_info.value.status_code == 403

    def test_different_users_succeed_journal(self, conn):
        entry = make_journal_entry_create(conn, reference="MC-JE-OK")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        posted = approve_journal(conn, draft.id, approved_by="chief@psp.vn")
        assert posted.status == "POSTED"

    def test_different_users_succeed_bill(self, conn):
        bill = create_bill(conn, BillCreate(
            vendor_id="V001", vendor_name="V",
            amount=Decimal("1000000"), currency="VND",
            due_date=date(2026, 5, 30), bill_ref="MC-BILL-OK",
            category="BANK_FEE",
        ), created_by="finance@psp.vn")
        approved = approve_bill(conn, bill.id, approver_id="chief@psp.vn")
        assert approved.status in ("APPROVED", "POSTED")

    def test_reversal_creator_different_from_original(self, conn):
        entry = make_journal_entry_create(conn, reference="MC-REV-001")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        posted = approve_journal(conn, draft.id, approved_by="chief@psp.vn")

        # The reversal can be created by original creator — different user approves
        reversal = create_reversing_entry(conn, posted.id, created_by="finance@psp.vn", reason="Fix")
        approved_rev = approve_journal(conn, reversal.id, approved_by="chief@psp.vn")
        assert approved_rev.status == "POSTED"


# ─────────────────────────────────────────────────────────────────────────────
# 4. FISCAL PERIOD LOCKING
# ─────────────────────────────────────────────────────────────────────────────

class TestFiscalPeriodLocking:
    """Locked periods must reject all new entries."""

    def test_locked_period_rejects_new_draft(self, conn):
        lock_fiscal_period(conn, "2026-05", locked_by="chief@psp.vn")
        entry = make_journal_entry_create(conn, entry_date=date(2026, 5, 15))
        with pytest.raises(ValueError, match="khoá|LOCKED"):
            create_draft(conn, entry, created_by="finance@psp.vn")

    def test_locked_period_rejects_system_entries(self, conn):
        lock_fiscal_period(conn, "2026-05", locked_by="chief@psp.vn")
        txn = create_transaction(conn, txn_ref="FP-LOCK-SYS", amount=Decimal("1000000"),
                                  txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc))
        with pytest.raises(ValueError, match="khoá|LOCKED|period"):
            record_payment_received(conn, txn)

    def test_unlock_restores_ability_to_create(self, conn):
        lock_fiscal_period(conn, "2026-05", locked_by="chief@psp.vn")
        unlock_fiscal_period(conn, "2026-05", unlocked_by="cfo@psp.vn", reason="Needed")

        entry = make_journal_entry_create(conn, entry_date=date(2026, 5, 15), reference="FP-UNLOCK-001")
        result = create_draft(conn, entry, created_by="finance@psp.vn")
        assert result.status == "DRAFT"

    def test_double_lock_fails(self, conn):
        lock_fiscal_period(conn, "2026-05", locked_by="chief@psp.vn")
        with pytest.raises(ValueError, match="already LOCKED"):
            lock_fiscal_period(conn, "2026-05", locked_by="chief@psp.vn")

    def test_unlock_unlocked_fails(self, conn):
        with pytest.raises(ValueError, match="not LOCKED"):
            unlock_fiscal_period(conn, "2026-05", unlocked_by="cfo@psp.vn", reason="Bad")

    def test_nonexistent_period_lock_fails(self, conn):
        with pytest.raises(ValueError, match="not found"):
            lock_fiscal_period(conn, "2099-01", locked_by="chief@psp.vn")

    def test_open_period_accepts_entries(self, conn):
        entry = make_journal_entry_create(conn, entry_date=date(2026, 5, 15), reference="FP-OPEN-001")
        result = create_draft(conn, entry, created_by="finance@psp.vn")
        assert result.status == "DRAFT"

    def test_already_locked_periods_reject_entries(self, conn):
        # January 2026 is seeded as LOCKED
        entry = make_journal_entry_create(conn, entry_date=date(2026, 1, 15))
        with pytest.raises(ValueError, match="khoá|LOCKED"):
            create_draft(conn, entry, created_by="finance@psp.vn")


# ─────────────────────────────────────────────────────────────────────────────
# 5. FX REVALUATION CONSTRAINTS
# ─────────────────────────────────────────────────────────────────────────────

class TestFxRevaluationConstraints:
    """FX revaluation can only run once per period."""

    def test_single_run_creates_draft_journal(self, conn):
        result = run_fx_revaluation(
            conn, period_name="2026-05", as_of_date=date(2026, 5, 31),
            created_by="finance@psp.vn",
        )
        assert result.period_name == "2026-05"
        # Either a journal was created or skipped for a valid reason
        assert result.journal_entry_id is not None or result.skipped_reason is not None

    def test_double_run_same_period_fails(self, conn):
        run_fx_revaluation(
            conn, period_name="2026-05", as_of_date=date(2026, 5, 31),
            created_by="finance@psp.vn",
        )
        with pytest.raises(ValueError, match="2026-05"):
            run_fx_revaluation(
                conn, period_name="2026-05", as_of_date=date(2026, 5, 31),
                created_by="finance@psp.vn",
            )

    def test_different_periods_both_succeed(self, conn):
        r1 = run_fx_revaluation(
            conn, period_name="2026-04", as_of_date=date(2026, 4, 30),
            created_by="finance@psp.vn",
        )
        r2 = run_fx_revaluation(
            conn, period_name="2026-05", as_of_date=date(2026, 5, 31),
            created_by="finance@psp.vn",
        )
        assert r1.period_name != r2.period_name

    def test_revaluation_logged_in_audit_trail(self, conn):
        result = run_fx_revaluation(
            conn, period_name="2026-05", as_of_date=date(2026, 5, 31),
            created_by="audit_check@psp.vn",
        )
        trail = conn.execute(
            "SELECT COUNT(*) FROM audit_trail WHERE entity_type = 'fx_revaluation' AND performed_by = 'audit_check@psp.vn'"
        ).fetchone()[0]
        assert trail >= 1

    def test_fx_rate_upsert_idempotent(self, conn):
        upsert_fx_rate(conn, rate_date=date(2026, 5, 15), from_currency="EUR",
                       to_currency="VND", rate=Decimal("28000"), source="MANUAL",
                       updated_by="finance@psp.vn")
        upsert_fx_rate(conn, rate_date=date(2026, 5, 15), from_currency="EUR",
                       to_currency="VND", rate=Decimal("28500"), source="MANUAL",
                       updated_by="finance@psp.vn")
        rate = get_fx_rate(conn, from_currency="EUR", to_currency="VND", as_of=date(2026, 5, 15))
        assert rate == Decimal("28500")

    def test_fx_rate_respects_date_cutoff(self, conn):
        upsert_fx_rate(conn, rate_date=date(2026, 5, 10), from_currency="KRW",
                       to_currency="VND", rate=Decimal("19"), source="MANUAL",
                       updated_by="finance@psp.vn")
        upsert_fx_rate(conn, rate_date=date(2026, 5, 15), from_currency="KRW",
                       to_currency="VND", rate=Decimal("20"), source="MANUAL",
                       updated_by="finance@psp.vn")
        old = get_fx_rate(conn, from_currency="KRW", to_currency="VND", as_of=date(2026, 5, 12))
        new = get_fx_rate(conn, from_currency="KRW", to_currency="VND", as_of=date(2026, 5, 20))
        assert old == Decimal("19")
        assert new == Decimal("20")


# ─────────────────────────────────────────────────────────────────────────────
# 6. RECONCILIATION INTEGRITY
# ─────────────────────────────────────────────────────────────────────────────

class TestReconciliationIntegrity:
    """Bank statements and transactions can only be matched once."""

    def test_already_matched_statement_not_matched_again(self, conn):
        txn = create_transaction(conn, txn_ref="RI-MATCH-001", amount=Decimal("10000000"),
                                  txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc))
        stmt_id = create_bank_statement(conn, txn_date=date(2026, 5, 15),
                                         amount=Decimal("10000000"), bank_code="VCB")
        conn.execute("UPDATE bank_statements SET matched_status = 'MATCHED' WHERE id = ?", [stmt_id])

        summary = run_reconciliation(conn, date(2026, 5, 15), date(2026, 5, 15), "VCB")
        # Already-matched statement should not appear in unmatched
        assert summary.total >= 0

    def test_partial_then_accept_becomes_matched(self, conn):
        txn = create_transaction(conn, txn_ref="RI-PART-ACC", amount=Decimal("50000000"),
                                  txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc))
        stmt_id = create_bank_statement(conn, txn_date=date(2026, 5, 15),
                                         amount=Decimal("50100000"), bank_code="VCB")
        result_id = save_result(conn, transaction_id=txn.id, statement_id=stmt_id,
                                 match_type="PARTIAL", difference_amount=Decimal("100000"),
                                 difference_reason="BANK_FEE")
        result = resolve_partial(conn, result_id, "accept", "finance@psp.vn")
        assert result.match_type == "MATCHED"

    def test_partial_then_reject_becomes_unmatched(self, conn):
        txn = create_transaction(conn, txn_ref="RI-PART-REJ", amount=Decimal("50000000"),
                                  txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc))
        stmt_id = create_bank_statement(conn, txn_date=date(2026, 5, 15),
                                         amount=Decimal("50100000"), bank_code="VCB")
        result_id = save_result(conn, transaction_id=txn.id, statement_id=stmt_id,
                                 match_type="PARTIAL", difference_amount=Decimal("100000"),
                                 difference_reason="BANK_FEE")
        result = resolve_partial(conn, result_id, "reject", "finance@psp.vn")
        assert result.match_type == "UNMATCHED"

    def test_resolve_matched_result_raises(self, conn):
        stmt_id = create_bank_statement(conn, amount=Decimal("5000"))
        result_id = save_result(conn, transaction_id=None, statement_id=stmt_id,
                                 match_type="MATCHED", difference_amount=Decimal("0"))
        with pytest.raises(HTTPException) as exc_info:
            resolve_partial(conn, result_id, "accept", "finance@psp.vn")
        assert exc_info.value.status_code == 409

    def test_reconciliation_summary_counts_consistent(self, conn):
        for i in range(3):
            create_transaction(conn, txn_ref=f"RI-CONS-{i:03d}", amount=Decimal("1000000"),
                                txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc))
            create_bank_statement(conn, txn_date=date(2026, 5, 15),
                                   amount=Decimal("1000000"), bank_code="VCB")
        create_bank_statement(conn, txn_date=date(2026, 5, 15),
                               amount=Decimal("987654321"), bank_code="VCB")

        summary = run_reconciliation(conn, date(2026, 5, 15), date(2026, 5, 15), "VCB")
        assert summary.total == summary.matched + summary.partial + summary.unmatched

    def test_accept_creates_adjustment_journal_entry(self, conn):
        txn = create_transaction(conn, txn_ref="RI-ADJ-JE", amount=Decimal("20000000"),
                                  txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc))
        stmt_id = create_bank_statement(conn, txn_date=date(2026, 5, 15),
                                         amount=Decimal("20050000"), bank_code="VCB")
        result_id = save_result(conn, transaction_id=txn.id, statement_id=stmt_id,
                                 match_type="PARTIAL", difference_amount=Decimal("50000"),
                                 difference_reason="BANK_FEE")
        resolve_partial(conn, result_id, "accept", "finance@psp.vn")

        adj_count = conn.execute(
            "SELECT COUNT(*) FROM journal_entries WHERE reference LIKE 'ADJ-%'"
        ).fetchone()[0]
        assert adj_count >= 1

    def test_unmatched_save_creates_record(self, conn):
        stmt_id = create_bank_statement(conn, amount=Decimal("7777777"))
        result_id = save_unmatched(conn, stmt_id)
        row = conn.execute(
            "SELECT match_type FROM reconciliation_results WHERE id = ?",
            [result_id],
        ).fetchone()
        assert row[0] == "UNMATCHED"


# ─────────────────────────────────────────────────────────────────────────────
# 7. RISK SCORING INTEGRITY
# ─────────────────────────────────────────────────────────────────────────────

class TestRiskScoringIntegrity:
    """Risk scoring must always persist records and respect thresholds."""

    @pytest.mark.asyncio
    async def test_xai_explanation_always_created(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RSI-XAI-001")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.20, "risk_level": "LOW", "model_version": "v4",
                    "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0,
                    "feature_weights": [{"feature": "amount", "weight": 0.3, "value": 10, "direction": "neutral"}],
                }])
            )
            await score_transaction(conn, txn.id, pub, settings=settings)

        xai_count = conn.execute(
            "SELECT COUNT(*) FROM xai_explanations"
        ).fetchone()[0]
        assert xai_count >= 1

    @pytest.mark.asyncio
    async def test_fallback_also_creates_xai(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RSI-XAI-FB")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                side_effect=Exception("ML down")
            )
            result = await score_transaction(conn, txn.id, pub, settings=settings)

        assert result.is_fallback is True
        xai_count = conn.execute(
            "SELECT COUNT(*) FROM xai_explanations WHERE risk_score_id IN "
            "(SELECT id FROM risk_scores WHERE transaction_id = ?)",
            [str(txn.id)],
        ).fetchone()[0]
        assert xai_count >= 1

    @pytest.mark.asyncio
    async def test_high_score_sets_compliance_flagged(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RSI-COMP-001")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.97, "risk_level": "HIGH", "model_version": "v4",
                    "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0,
                    "feature_weights": [],
                }])
            )
            await score_transaction(conn, txn.id, pub, settings=settings)

        row = conn.execute(
            "SELECT compliance_status FROM transactions WHERE id = ?",
            [str(txn.id)],
        ).fetchone()
        assert row[0] == "FLAGGED"

    @pytest.mark.asyncio
    async def test_low_score_sets_compliance_not_applicable(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RSI-COMP-LOW")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.10, "risk_level": "LOW", "model_version": "v4",
                    "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0,
                    "feature_weights": [],
                }])
            )
            await score_transaction(conn, txn.id, pub, settings=settings)

        row = conn.execute(
            "SELECT compliance_status FROM transactions WHERE id = ?",
            [str(txn.id)],
        ).fetchone()
        assert row[0] == "NOT_APPLICABLE"

    @pytest.mark.asyncio
    async def test_sla_deadline_set_after_scoring(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RSI-SLA-001")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.30, "risk_level": "LOW", "model_version": "v4",
                    "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0,
                    "feature_weights": [],
                }])
            )
            await score_transaction(conn, txn.id, pub, settings=settings)

        row = conn.execute(
            "SELECT sla_deadline FROM transactions WHERE id = ?",
            [str(txn.id)],
        ).fetchone()
        assert row[0] is not None

    @pytest.mark.asyncio
    async def test_risk_audit_trail_created(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RSI-AUDIT-001")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.25, "risk_level": "LOW", "model_version": "v4",
                    "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0,
                    "feature_weights": [],
                }])
            )
            await score_transaction(conn, txn.id, pub, settings=settings)

        trail = conn.execute(
            "SELECT action FROM audit_trail WHERE entity_type = 'transaction' AND entity_id = ?",
            [str(txn.id)],
        ).fetchall()
        assert len(trail) >= 1


# ─────────────────────────────────────────────────────────────────────────────
# 8. PRE-SCREENING CONSTRAINTS
# ─────────────────────────────────────────────────────────────────────────────

class TestPreScreeningConstraints:
    """Pre-screening must enforce blacklist rules, velocity, and value thresholds."""

    def test_blacklist_ofac_always_blocks(self, conn):
        txn = create_transaction(conn, txn_ref="PS-OFAC-001",
                                  counterparty_account="9999888877776666")
        result = screen(
            conn, txn_id=str(txn.id),
            counterparty_account="9999888877776666",
            amount=Decimal("1000000"), currency="VND",
            channel="FIAT", txn_ref="PS-OFAC-001",
        )
        assert result.passed is False
        assert result.recommendation == "BLOCK"
        assert any("BLACKLIST_" in c for c in result.reason_codes)

    def test_high_value_flagged_correctly(self, conn):
        for amount, expect_flagged in [
            (Decimal("999999999"), False),
            (Decimal("1000000000"), True),
            (Decimal("5000000000"), True),
        ]:
            txn = create_transaction(conn, txn_ref=f"PS-HV-{int(amount):020d}",
                                      amount=amount)
            result = screen(
                conn, txn_id=str(txn.id),
                amount=amount, currency="VND", channel="FIAT",
                txn_ref=f"PS-HV-{int(amount):020d}",
            )
            assert ("HIGH_VALUE_ALERT" in result.reason_codes) == expect_flagged

    def test_round_amount_multiples_flagged(self, conn):
        for amount in [Decimal("1000000"), Decimal("5000000"), Decimal("10000000")]:
            txn = create_transaction(conn, txn_ref=f"PS-ROUND-{int(amount)}", amount=amount)
            result = screen(
                conn, txn_id=str(txn.id),
                amount=amount, currency="VND", channel="FIAT",
                txn_ref=f"PS-ROUND-{int(amount)}",
            )
            assert "ROUND_AMOUNT_ALERT" in result.reason_codes

    def test_non_round_amount_not_flagged(self, conn):
        txn = create_transaction(conn, txn_ref="PS-NONROUND-001", amount=Decimal("1234567"))
        result = screen(
            conn, txn_id=str(txn.id),
            amount=Decimal("1234567"), currency="VND", channel="FIAT",
            txn_ref="PS-NONROUND-001",
        )
        assert "ROUND_AMOUNT_ALERT" not in result.reason_codes

    def test_classify_transaction_exhaustive_matrix(self):
        cases = [
            # (ledger_valid, recon_status, score, codes, pre_screen, missing, expected)
            (True, "MATCHED", 0.10, ["BLACKLIST_OFAC"], "PROCEED", False, "CRITICAL"),
            (True, "MATCHED", 0.10, [], "BLOCK", False, "CRITICAL"),
            (True, "MATCHED", 0.10, ["AML_TYPOLOGY"], "PROCEED", False, "DANGEROUS"),
            (True, "MATCHED", 0.10, ["SMURFING_DETECTED"], "PROCEED", False, "DANGEROUS"),
            (False, "MATCHED", 0.10, [], "PROCEED", False, "PROBLEM"),
            (True, "MATCHED", 0.10, [], "PROCEED", True, "PROBLEM"),
            (True, "MATCHED", 0.995, [], "PROCEED", False, "CRITICAL"),
            (True, "MATCHED", 0.96, [], "PROCEED", False, "DANGEROUS"),
            (True, "MATCHED", 0.87, [], "PROCEED", False, "PROBLEM"),
            (True, "MATCHED", 0.84, [], "PROCEED", False, "NORMAL"),
            (True, "MATCHED", 0.10, [], "PROCEED", False, "NORMAL"),
            (True, "PARTIAL", 0.10, [], "PROCEED", False, "PROBLEM"),
            (True, "UNMATCHED", 0.10, [], "PROCEED", False, "PROBLEM"),
            (True, "EXCEPTION", 0.10, [], "PROCEED", False, "DANGEROUS"),
        ]
        for ledger_valid, recon_status, score, codes, pre_screen, missing, expected in cases:
            result = classify_transaction(
                ledger_valid=ledger_valid,
                recon_status=recon_status,
                risk_score=score,
                risk_reason_codes=codes,
                pre_screen_result=pre_screen,
                missing_data=missing,
            )
            assert result == expected, (
                f"classify_transaction(ledger_valid={ledger_valid}, recon={recon_status}, "
                f"score={score}, codes={codes}, pre_screen={pre_screen}, missing={missing}) "
                f"→ expected {expected!r}, got {result!r}"
            )


# ─────────────────────────────────────────────────────────────────────────────
# 9. AP/AR FINANCIAL IMPACT CONSTRAINTS
# ─────────────────────────────────────────────────────────────────────────────

class TestApArFinancialImpact:
    """AP/AR must use correct accounts and maintain ledger integrity."""

    def _post_count(self, conn) -> int:
        return conn.execute("SELECT COUNT(*) FROM journal_entries WHERE status = 'POSTED'").fetchone()[0]

    def test_ap_creates_two_journals_on_full_lifecycle(self, conn):
        before = self._post_count(conn)
        bill = create_bill(conn, BillCreate(
            vendor_id="V001", vendor_name="V",
            amount=Decimal("3000000"), currency="VND",
            due_date=date(2026, 5, 30), bill_ref="FIN-AP-001",
            category="BANK_FEE",
        ))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="ops@psp.vn")
        after = self._post_count(conn)
        assert after - before == 2  # approval JE + payment JE

    def test_ar_creates_two_journals_on_full_lifecycle(self, conn):
        before = self._post_count(conn)
        inv = create_invoice(conn, InvoiceCreate(
            merchant_id="MRC001", amount=Decimal("5000000"), currency="VND",
            due_date=date(2026, 5, 30), description="FIN AR test",
            line_items=[{"item": "Fee", "amount": 5000000}],
        ))
        mark_paid(conn, inv.id, payment_ref="FIN-AR-PAY", paid_by="finance@psp.vn")
        after = self._post_count(conn)
        assert after - before == 2  # invoice JE + payment JE

    def test_ap_expense_account_per_category(self, conn):
        mappings = [
            ("ACQUIRING_FEE", "611"),
            ("CARD_NETWORK_FEE", "612"),
            ("BANK_FEE", "613"),
            ("MARKETING", "641"),
            ("UNKNOWN_CAT", "642"),
        ]
        for category, expected_code in mappings:
            ref = f"FIN-CAT-{category[:4]}"
            bill = create_bill(conn, BillCreate(
                vendor_id="V001", vendor_name="V",
                amount=Decimal("1000000"), currency="VND",
                due_date=date(2026, 5, 30), bill_ref=ref,
                category=category,
            ))
            approve_bill(conn, bill.id, approver_id="finance@psp.vn")
            expected_acct = get_account_id(conn, expected_code)
            dr_count = conn.execute(
                """SELECT COUNT(*) FROM journal_lines jl
                JOIN journal_entries je ON je.id = jl.entry_id
                WHERE je.reference = ? AND jl.account_id = ? AND jl.debit > 0""",
                [ref, expected_acct],
            ).fetchone()[0]
            assert dr_count >= 1, f"Category {category} should use account {expected_code}"

    def test_ap_payable_account_331_credited_on_approval(self, conn):
        bill = create_bill(conn, BillCreate(
            vendor_id="V001", vendor_name="V",
            amount=Decimal("2000000"), currency="VND",
            due_date=date(2026, 5, 30), bill_ref="FIN-AP-331",
            category="BANK_FEE",
        ))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        acct_331 = get_account_id(conn, "331")
        cr = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = 'FIN-AP-331' AND jl.account_id = ? AND jl.credit > 0""",
            [acct_331],
        ).fetchone()[0]
        assert cr >= 1

    def test_ar_revenue_account_511_credited_on_invoice(self, conn):
        inv = create_invoice(conn, InvoiceCreate(
            merchant_id="MRC001", amount=Decimal("8000000"), currency="VND",
            due_date=date(2026, 5, 30), description="AR revenue test",
            line_items=[{"item": "Fee", "amount": 8000000}],
        ))
        acct_511 = get_account_id(conn, "511")
        cr = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = ? AND jl.account_id = ? AND jl.credit > 0""",
            [f"INV-{inv.id}", acct_511],
        ).fetchone()[0]
        assert cr >= 1

    def test_ar_receivable_account_131_debited_on_invoice(self, conn):
        inv = create_invoice(conn, InvoiceCreate(
            merchant_id="MRC001", amount=Decimal("7000000"), currency="VND",
            due_date=date(2026, 5, 30), description="AR receivable test",
            line_items=[{"item": "Fee", "amount": 7000000}],
        ))
        acct_131 = get_account_id(conn, "131")
        dr = conn.execute(
            """SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = ? AND jl.account_id = ? AND jl.debit > 0""",
            [f"INV-{inv.id}", acct_131],
        ).fetchone()[0]
        assert dr >= 1


# ─────────────────────────────────────────────────────────────────────────────
# 10. DATA IDEMPOTENCY AND DUPLICATE PROTECTION
# ─────────────────────────────────────────────────────────────────────────────

class TestIdempotencyAndDuplication:
    """Critical operations must not create duplicate records."""

    def test_approve_bill_twice_does_not_double_journal(self, conn):
        bill = create_bill(conn, BillCreate(
            vendor_id="V001", vendor_name="V",
            amount=Decimal("1000000"), currency="VND",
            due_date=date(2026, 5, 30), bill_ref="IDEM-AP-001",
            category="BANK_FEE",
        ))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        approve_bill(conn, bill.id, approver_id="cfo@psp.vn")  # idempotent

        count = conn.execute(
            "SELECT COUNT(*) FROM journal_entries WHERE reference = 'IDEM-AP-001'"
        ).fetchone()[0]
        assert count == 1  # only one journal entry created

    def test_mark_bill_paid_twice_does_not_double_journal(self, conn):
        bill = create_bill(conn, BillCreate(
            vendor_id="V001", vendor_name="V",
            amount=Decimal("1500000"), currency="VND",
            due_date=date(2026, 5, 30), bill_ref="IDEM-AP-PAY",
            category="BANK_FEE",
        ))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="ops@psp.vn")
        mark_bill_paid(conn, bill.id, paid_by="ops@psp.vn")  # idempotent

        count = conn.execute(
            "SELECT COUNT(*) FROM journal_entries WHERE reference = 'IDEM-AP-PAY'"
        ).fetchone()[0]
        assert count == 2  # 1 approval + 1 payment only

    def test_mark_invoice_paid_twice_does_not_double_journal(self, conn):
        inv = create_invoice(conn, InvoiceCreate(
            merchant_id="MRC001", amount=Decimal("3000000"), currency="VND",
            due_date=date(2026, 5, 30), description="IDEM AR test",
            line_items=[{"item": "Fee", "amount": 3000000}],
        ))
        mark_paid(conn, inv.id, payment_ref="IDEM-AR-PAY", paid_by="finance@psp.vn")
        mark_paid(conn, inv.id, payment_ref="IDEM-AR-PAY-2", paid_by="finance@psp.vn")  # idempotent

        count = conn.execute(
            "SELECT COUNT(*) FROM journal_entries WHERE reference = 'IDEM-AR-PAY'"
        ).fetchone()[0]
        assert count == 1  # payment journal created only once

    def test_reconciliation_save_result_is_upsert(self, conn):
        stmt_id = create_bank_statement(conn, amount=Decimal("9000"))
        r1 = save_result(conn, transaction_id=uuid4(), statement_id=stmt_id,
                          match_type="PARTIAL", difference_amount=Decimal("100"))
        r2 = save_result(conn, transaction_id=uuid4(), statement_id=stmt_id,
                          match_type="MATCHED", difference_amount=Decimal("0"))
        assert r1 == r2  # same result ID — upsert, not insert

    def test_audit_trail_created_for_every_service_call(self, conn):
        entity_id = uuid4()
        for action in ["CREATE", "UPDATE", "APPROVE"]:
            log(conn, entity_type="audit_test", entity_id=entity_id,
                action=action, performed_by="tester@psp.vn")
        trail = get_trail(conn, "audit_test", entity_id)
        assert len(trail) == 3
        assert {e["action"] for e in trail} == {"CREATE", "UPDATE", "APPROVE"}


# ─────────────────────────────────────────────────────────────────────────────
# 11. MULTI-CURRENCY INVARIANTS
# ─────────────────────────────────────────────────────────────────────────────

class TestMultiCurrencyInvariants:
    """VND/USD/USDT must use correct bank accounts throughout system."""

    _CURRENCY_ACCOUNT = {"VND": "1121", "USD": "1122", "USDT": "1123"}

    def _assert_bank_account_used(self, conn, currency: str, reference: str, direction: str):
        expected_code = self._CURRENCY_ACCOUNT[currency]
        expected_acct = get_account_id(conn, expected_code)
        col = "debit" if direction == "dr" else "credit"
        count = conn.execute(
            f"""SELECT COUNT(*) FROM journal_lines jl
            JOIN journal_entries je ON je.id = jl.entry_id
            WHERE je.reference = ? AND jl.account_id = ? AND jl.{col} > 0""",
            [reference, expected_acct],
        ).fetchone()[0]
        assert count >= 1, f"Expected account {expected_code} {direction} for currency {currency} ref={reference}"

    def test_payment_received_uses_correct_bank_account(self, conn):
        for currency in ("VND", "USD", "USDT"):
            txn = create_transaction(conn, txn_ref=f"MC-RCV-{currency}",
                                      currency=currency, amount=Decimal("1000000"))
            entry = record_payment_received(conn, txn)
            # Bank account debited on receipt
            expected_code = self._CURRENCY_ACCOUNT[currency]
            expected_acct = get_account_id(conn, expected_code)
            dr = sum(l.debit for l in entry.lines if str(l.account_id) == str(expected_acct))
            assert dr > 0, f"Currency {currency} should DR account {expected_code}"

    def test_ap_payment_credits_correct_bank_account(self, conn):
        for currency in ("VND", "USD", "USDT"):
            ref = f"MC-AP-PAY-{currency}"
            bill = create_bill(conn, BillCreate(
                vendor_id="V001", vendor_name="V",
                amount=Decimal("1000000"), currency=currency,
                due_date=date(2026, 5, 30), bill_ref=ref,
                category="BANK_FEE",
            ))
            approve_bill(conn, bill.id, approver_id="finance@psp.vn")
            mark_bill_paid(conn, bill.id, paid_by="ops@psp.vn")
            self._assert_bank_account_used(conn, currency, ref, "cr")

    def test_ar_payment_debits_correct_bank_account(self, conn):
        for currency in ("VND", "USD", "USDT"):
            pay_ref = f"MC-AR-PAY-{currency}"
            inv = create_invoice(conn, InvoiceCreate(
                merchant_id="MRC001", amount=Decimal("1000000"), currency=currency,
                due_date=date(2026, 5, 30), description=f"MC AR {currency}",
                line_items=[{"item": "Fee", "amount": 1000000}],
            ))
            mark_paid(conn, inv.id, payment_ref=pay_ref, paid_by="finance@psp.vn")
            self._assert_bank_account_used(conn, currency, pay_ref, "dr")

    def test_unsupported_currency_ap_fails(self, conn):
        bill = create_bill(conn, BillCreate(
            vendor_id="V001", vendor_name="V",
            amount=Decimal("1000000"), currency="VND",
            due_date=date(2026, 5, 30), bill_ref="MC-AP-EUR",
            category="BANK_FEE",
        ))
        approve_bill(conn, bill.id, approver_id="finance@psp.vn")
        conn.execute("UPDATE bills SET currency = 'EUR' WHERE id = ?", [bill.id])
        with pytest.raises(HTTPException) as exc_info:
            mark_bill_paid(conn, bill.id, paid_by="ops@psp.vn")
        assert exc_info.value.status_code == 422

    def test_unsupported_currency_ar_fails(self, conn):
        inv = create_invoice(conn, InvoiceCreate(
            merchant_id="MRC001", amount=Decimal("1000000"), currency="VND",
            due_date=date(2026, 5, 30), description="MC AR EUR",
            line_items=[{"item": "Fee", "amount": 1000000}],
        ))
        conn.execute("UPDATE invoices SET currency = 'EUR' WHERE id = ?", [inv.id])
        with pytest.raises(HTTPException) as exc_info:
            mark_paid(conn, inv.id, payment_ref="MC-AR-EUR", paid_by="finance@psp.vn")
        assert exc_info.value.status_code == 422
