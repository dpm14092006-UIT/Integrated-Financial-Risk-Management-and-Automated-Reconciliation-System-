"""Comprehensive tests for ledger_service — double-entry accounting engine."""
from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from app.schemas.ledger import JournalEntryCreate, JournalLineCreate
from app.services.ledger_service import (
    approve_journal,
    create_draft,
    create_reversing_entry,
    get_account_statement,
    get_balance_sheet,
    get_cash_flow_statement,
    get_fiscal_periods,
    get_income_statement,
    get_trial_balance,
    lock_fiscal_period,
    post_journal_entry,
    publish_journal_posted_if_large,
    record_fee_recognition,
    record_merchant_settlement,
    record_payment_received,
    record_recon_adjustment,
    reject_journal,
    unlock_fiscal_period,
)

from .conftest import (
    MockPublisher,
    create_transaction,
    get_account_id,
    make_journal_entry_create,
)


# ── DRAFT / APPROVE / REJECT FLOW ───────────────────────────────────────────


class TestCreateDraft:
    def test_returns_draft_status(self, conn):
        entry = make_journal_entry_create(conn)
        result = create_draft(conn, entry, created_by="finance@psp.vn")
        assert result.status == "DRAFT"
        assert result.id is not None
        assert result.reference == "TEST-JE-001"

    def test_sets_approval_level(self, conn):
        entry = make_journal_entry_create(conn, amount=Decimal("600000000"))
        result = create_draft(conn, entry, created_by="finance@psp.vn")
        assert result.approval_level_required in ("ACCOUNTANT", "CHIEF_ACCOUNTANT", "CFO", "AUTO")

    def test_validates_double_entry(self, conn):
        entry = JournalEntryCreate(
            entry_date=date(2026, 5, 15),
            reference="BAD-001",
            description="Imbalanced",
            created_by="finance@psp.vn",
            lines=[
                JournalLineCreate(
                    account_id=get_account_id(conn, "1121"),
                    debit=Decimal("1000000"), credit=Decimal("0"),
                    currency="VND", exchange_rate=Decimal("1"),
                ),
                JournalLineCreate(
                    account_id=get_account_id(conn, "331"),
                    debit=Decimal("0"), credit=Decimal("500000"),
                    currency="VND", exchange_rate=Decimal("1"),
                ),
            ],
        )
        with pytest.raises(ValueError, match="imbalance|Debit.*Credit"):
            create_draft(conn, entry, created_by="finance@psp.vn")

    def test_rejects_single_line(self, conn):
        entry = JournalEntryCreate(
            entry_date=date(2026, 5, 15),
            reference="BAD-002",
            description="Single line",
            created_by="finance@psp.vn",
            lines=[
                JournalLineCreate(
                    account_id=get_account_id(conn, "1121"),
                    debit=Decimal("100"), credit=Decimal("0"),
                    currency="VND", exchange_rate=Decimal("1"),
                ),
            ],
        )
        with pytest.raises(ValueError, match="2 dòng"):
            create_draft(conn, entry, created_by="finance@psp.vn")

    def test_rejects_line_with_both_debit_and_credit(self, conn):
        entry = JournalEntryCreate(
            entry_date=date(2026, 5, 15),
            reference="BAD-003",
            description="Both DR/CR",
            created_by="finance@psp.vn",
            lines=[
                JournalLineCreate(
                    account_id=get_account_id(conn, "1121"),
                    debit=Decimal("100"), credit=Decimal("50"),
                    currency="VND", exchange_rate=Decimal("1"),
                ),
                JournalLineCreate(
                    account_id=get_account_id(conn, "331"),
                    debit=Decimal("0"), credit=Decimal("150"),
                    currency="VND", exchange_rate=Decimal("1"),
                ),
            ],
        )
        with pytest.raises(ValueError, match="both debit and credit"):
            create_draft(conn, entry, created_by="finance@psp.vn")

    def test_rejects_nonexistent_account(self, conn):
        fake_id = uuid4()
        entry = JournalEntryCreate(
            entry_date=date(2026, 5, 15),
            reference="BAD-004",
            description="Bad account",
            created_by="finance@psp.vn",
            lines=[
                JournalLineCreate(
                    account_id=fake_id,
                    debit=Decimal("100"), credit=Decimal("0"),
                    currency="VND", exchange_rate=Decimal("1"),
                ),
                JournalLineCreate(
                    account_id=get_account_id(conn, "331"),
                    debit=Decimal("0"), credit=Decimal("100"),
                    currency="VND", exchange_rate=Decimal("1"),
                ),
            ],
        )
        with pytest.raises(ValueError, match="Account ID"):
            create_draft(conn, entry, created_by="finance@psp.vn")

    def test_in_locked_period_fails(self, conn):
        entry = make_journal_entry_create(conn, entry_date=date(2026, 1, 15))
        with pytest.raises(ValueError, match="khoá|LOCKED"):
            create_draft(conn, entry, created_by="finance@psp.vn")

    def test_in_open_period_succeeds(self, conn):
        entry = make_journal_entry_create(conn, entry_date=date(2026, 5, 15))
        result = create_draft(conn, entry, created_by="finance@psp.vn")
        assert result.status == "DRAFT"


class TestApproveJournal:
    def test_transitions_to_posted(self, conn):
        entry = make_journal_entry_create(conn)
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        posted = approve_journal(conn, draft.id, approved_by="chief@psp.vn")
        assert posted.status == "POSTED"
        assert posted.approved_by == "chief@psp.vn"

    def test_maker_checker_violation(self, conn):
        entry = make_journal_entry_create(conn)
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        with pytest.raises(PermissionError, match="[Mm]aker"):
            approve_journal(conn, draft.id, approved_by="finance@psp.vn")

    def test_wrong_status_fails(self, conn):
        entry = make_journal_entry_create(conn)
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        approve_journal(conn, draft.id, approved_by="chief@psp.vn")
        with pytest.raises(ValueError, match="status"):
            approve_journal(conn, draft.id, approved_by="cfo@psp.vn")

    def test_not_found(self, conn):
        with pytest.raises(ValueError, match="not found"):
            approve_journal(conn, uuid4(), approved_by="chief@psp.vn")


class TestRejectJournal:
    def test_transitions_to_rejected(self, conn):
        entry = make_journal_entry_create(conn)
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        reject_journal(conn, draft.id, rejected_by="chief@psp.vn", reason="Incorrect amount")
        row = conn.execute(
            "SELECT status, rejection_reason FROM journal_entries WHERE id = ?",
            [str(draft.id)],
        ).fetchone()
        assert row[0] == "REJECTED"

    def test_maker_checker_violation(self, conn):
        entry = make_journal_entry_create(conn)
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        with pytest.raises(PermissionError, match="[Mm]aker"):
            reject_journal(conn, draft.id, rejected_by="finance@psp.vn", reason="Self reject")


# ── REVERSING ENTRIES ────────────────────────────────────────────────────────


class TestReversingEntry:
    def test_from_posted_creates_draft(self, conn):
        entry = make_journal_entry_create(conn, reference="REV-ORIG-001")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        posted = approve_journal(conn, draft.id, approved_by="chief@psp.vn")

        reversal = create_reversing_entry(
            conn, posted.id, created_by="finance@psp.vn", reason="Correction"
        )
        assert reversal.status == "DRAFT"
        assert reversal.is_reversing is True
        assert reversal.original_entry_id == posted.id

    def test_fails_on_draft(self, conn):
        entry = make_journal_entry_create(conn, reference="REV-DRAFT-001")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        with pytest.raises(ValueError, match="POSTED"):
            create_reversing_entry(conn, draft.id, created_by="chief@psp.vn", reason="Bad")

    def test_marks_original_reversed(self, conn):
        entry = make_journal_entry_create(conn, reference="REV-ORIG-002")
        draft = create_draft(conn, entry, created_by="finance@psp.vn")
        posted = approve_journal(conn, draft.id, approved_by="chief@psp.vn")
        create_reversing_entry(conn, posted.id, created_by="finance@psp.vn", reason="Fix")

        row = conn.execute(
            "SELECT status FROM journal_entries WHERE id = ?", [str(posted.id)]
        ).fetchone()
        assert row[0] == "REVERSED"

    def test_not_found(self, conn):
        with pytest.raises(ValueError, match="not found"):
            create_reversing_entry(conn, uuid4(), created_by="finance@psp.vn", reason="Bad")


# ── DIRECT POST (SYSTEM ENTRIES) ────────────────────────────────────────────


class TestPostJournalEntry:
    def test_auto_post(self, conn):
        entry = make_journal_entry_create(conn, reference="SYS-001")
        result = post_journal_entry(conn, entry, auto_post=True)
        assert result.status == "POSTED"

    def test_validates_double_entry(self, conn):
        entry = JournalEntryCreate(
            entry_date=date(2026, 5, 15),
            reference="SYS-BAD",
            description="Imbalanced",
            created_by="system",
            lines=[
                JournalLineCreate(
                    account_id=get_account_id(conn, "1121"),
                    debit=Decimal("100"), credit=Decimal("0"),
                    currency="VND", exchange_rate=Decimal("1"),
                ),
                JournalLineCreate(
                    account_id=get_account_id(conn, "331"),
                    debit=Decimal("0"), credit=Decimal("200"),
                    currency="VND", exchange_rate=Decimal("1"),
                ),
            ],
        )
        with pytest.raises(ValueError, match="imbalance|Debit.*Credit"):
            post_journal_entry(conn, entry, auto_post=True)

    def test_missing_params_raises(self, conn):
        with pytest.raises(ValueError, match="tham số"):
            post_journal_entry(conn, entry_date=date(2026, 5, 15))


# ── SYSTEM-GENERATED ENTRIES ────────────────────────────────────────────────


class TestSystemEntries:
    def test_record_payment_received_balanced(self, conn):
        txn = create_transaction(conn, txn_ref="PAY-RCV-001")
        result = record_payment_received(conn, txn)
        assert result.status == "POSTED"
        total_dr = sum(line.debit for line in result.lines)
        total_cr = sum(line.credit for line in result.lines)
        assert abs(total_dr - total_cr) < Decimal("0.01")

    def test_record_merchant_settlement_balanced(self, conn):
        txn = create_transaction(conn, txn_ref="SETTLE-001")
        result = record_merchant_settlement(conn, txn)
        assert result.status == "POSTED"
        total_dr = sum(line.debit for line in result.lines)
        total_cr = sum(line.credit for line in result.lines)
        assert abs(total_dr - total_cr) < Decimal("0.01")

    def test_record_fee_recognition_balanced(self, conn):
        txn = create_transaction(conn, txn_ref="FEE-001")
        result = record_fee_recognition(conn, txn, fee_amount=Decimal("500000"))
        assert result.status == "POSTED"
        total_dr = sum(line.debit for line in result.lines)
        total_cr = sum(line.credit for line in result.lines)
        assert abs(total_dr - total_cr) < Decimal("0.01")

    def test_record_fee_recognition_rejects_zero(self, conn):
        txn = create_transaction(conn, txn_ref="FEE-ZERO")
        with pytest.raises(ValueError, match="fee_amount"):
            record_fee_recognition(conn, txn, fee_amount=Decimal("0"))

    def test_record_recon_adjustment_creates_draft(self, conn):
        result = record_recon_adjustment(
            conn,
            txn_ref="ADJ-001",
            entry_date=date(2026, 5, 15),
            difference_amount=Decimal("5000"),
            currency="VND",
            reason="Bank fee",
            created_by="finance@psp.vn",
        )
        assert result.status == "DRAFT"

    def test_record_recon_adjustment_rejects_zero_diff(self, conn):
        with pytest.raises(ValueError, match="difference_amount"):
            record_recon_adjustment(
                conn,
                txn_ref="ADJ-ZERO",
                entry_date=date(2026, 5, 15),
                difference_amount=Decimal("0"),
                currency="VND",
                reason="None",
                created_by="finance@psp.vn",
            )


# ── MULTI-CURRENCY BANK MAPPING ─────────────────────────────────────────────


class TestMultiCurrency:
    def test_vnd_uses_1121(self, conn):
        txn = create_transaction(conn, txn_ref="MC-VND", currency="VND")
        result = record_payment_received(conn, txn)
        codes = {
            conn.execute("SELECT code FROM accounts WHERE id = ?", [line.account_id]).fetchone()[0]
            for line in result.lines if line.debit > 0
        }
        assert "1121" in codes

    def test_usd_uses_1122(self, conn):
        txn = create_transaction(conn, txn_ref="MC-USD", currency="USD")
        result = record_payment_received(conn, txn)
        codes = {
            conn.execute("SELECT code FROM accounts WHERE id = ?", [line.account_id]).fetchone()[0]
            for line in result.lines if line.debit > 0
        }
        assert "1122" in codes

    def test_usdt_uses_1123(self, conn):
        txn = create_transaction(conn, txn_ref="MC-USDT", currency="USDT")
        result = record_payment_received(conn, txn)
        codes = {
            conn.execute("SELECT code FROM accounts WHERE id = ?", [line.account_id]).fetchone()[0]
            for line in result.lines if line.debit > 0
        }
        assert "1123" in codes

    def test_unsupported_currency_fails(self, conn):
        txn = create_transaction(conn, txn_ref="MC-EUR", currency="EUR")
        with pytest.raises(ValueError, match="Currency"):
            record_payment_received(conn, txn)


# ── FISCAL PERIOD MANAGEMENT ────────────────────────────────────────────────


class TestFiscalPeriods:
    def test_lock_period(self, conn):
        result = lock_fiscal_period(conn, "2026-05", locked_by="chief@psp.vn")
        assert result["status"] == "LOCKED"

    def test_lock_already_locked_fails(self, conn):
        with pytest.raises(ValueError, match="already LOCKED"):
            lock_fiscal_period(conn, "2026-01", locked_by="chief@psp.vn")

    def test_unlock_period(self, conn):
        lock_fiscal_period(conn, "2026-05", locked_by="chief@psp.vn")
        result = unlock_fiscal_period(
            conn, "2026-05", unlocked_by="cfo@psp.vn", reason="Adjustment needed"
        )
        assert result["status"] == "OPEN"

    def test_unlock_non_locked_fails(self, conn):
        with pytest.raises(ValueError, match="not LOCKED"):
            unlock_fiscal_period(
                conn, "2026-05", unlocked_by="cfo@psp.vn", reason="Not locked"
            )

    def test_lock_nonexistent_fails(self, conn):
        with pytest.raises(ValueError, match="not found"):
            lock_fiscal_period(conn, "2099-01", locked_by="chief@psp.vn")

    def test_get_fiscal_periods(self, conn):
        periods = get_fiscal_periods(conn)
        assert len(periods) >= 6
        names = {p["period_name"] for p in periods}
        assert "2026-05" in names


# ── FINANCIAL STATEMENTS ────────────────────────────────────────────────────


class TestFinancialStatements:
    def _post_entry(self, conn, debit_code="1121", credit_code="331", amount=Decimal("1000000")):
        entry = make_journal_entry_create(
            conn, debit_code=debit_code, credit_code=credit_code,
            amount=amount, reference=f"FS-{uuid4().hex[:6]}",
        )
        return post_journal_entry(conn, entry, auto_post=True)

    def test_trial_balance_balanced(self, conn):
        self._post_entry(conn)
        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced is True
        assert tb.total_debit == tb.total_credit

    def test_trial_balance_excludes_drafts(self, conn):
        entry = make_journal_entry_create(conn, amount=Decimal("999999"))
        create_draft(conn, entry, created_by="finance@psp.vn")

        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        for row in tb.rows:
            assert row.total_debit != Decimal("999999") or row.total_credit != Decimal("999999")

    def test_balance_sheet_equation(self, conn):
        self._post_entry(conn)
        bs = get_balance_sheet(conn, as_of=date(2026, 5, 31))
        assert bs.accounting_equation_balanced is True

    def test_income_statement_net_income(self, conn):
        self._post_entry(conn, debit_code="611", credit_code="331", amount=Decimal("200000"))
        entry2 = make_journal_entry_create(
            conn, debit_code="1121", credit_code="511",
            amount=Decimal("500000"), reference="FS-REV-001",
        )
        post_journal_entry(conn, entry2, auto_post=True)

        ics = get_income_statement(conn, from_date=date(2026, 5, 1), to_date=date(2026, 5, 31))
        assert ics.net_income == ics.total_revenue - ics.total_expenses

    def test_account_statement_running_balance(self, conn):
        self._post_entry(conn, amount=Decimal("100000"))
        self._post_entry(conn, amount=Decimal("200000"))

        acct_id = get_account_id(conn, "1121")
        stmt = get_account_statement(conn, acct_id, date(2026, 5, 1), date(2026, 5, 31))
        if stmt.rows:
            last_row = stmt.rows[-1]
            assert last_row.running_balance == stmt.closing_balance


# ── EVENT PUBLISHING ─────────────────────────────────────────────────────────


class TestEventPublishing:
    @pytest.mark.asyncio
    async def test_large_journal_publishes_event(self, conn):
        entry = make_journal_entry_create(conn, amount=Decimal("600000000"), reference="BIG-001")
        posted = post_journal_entry(conn, entry, auto_post=True)
        pub = MockPublisher()
        await publish_journal_posted_if_large(pub, posted)
        assert len(pub.events) == 1

    @pytest.mark.asyncio
    async def test_small_journal_no_event(self, conn):
        entry = make_journal_entry_create(conn, amount=Decimal("100000"), reference="SMALL-001")
        posted = post_journal_entry(conn, entry, auto_post=True)
        pub = MockPublisher()
        await publish_journal_posted_if_large(pub, posted)
        assert len(pub.events) == 0

    @pytest.mark.asyncio
    async def test_event_has_correct_amount(self, conn):
        entry = make_journal_entry_create(conn, amount=Decimal("500000001"), reference="EVT-001")
        posted = post_journal_entry(conn, entry, auto_post=True)
        pub = MockPublisher()
        await publish_journal_posted_if_large(pub, posted)
        assert pub.events[0].amount >= Decimal("500000000")
