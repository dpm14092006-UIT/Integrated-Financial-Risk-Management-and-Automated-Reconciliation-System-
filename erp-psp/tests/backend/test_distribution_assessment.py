"""Cost Allocation — Distribution vs Assessment cycle distinction.

Theo curriculum SAP CO:
- DISTRIBUTION: chi phí được phân bổ qua primary cost element. Sender/receiver
  giữ identity của primary CE (ví dụ Rent Expense vẫn là Rent Expense).
  Journal entry: DR primary_account @receiver / CR primary_account @sender

- ASSESSMENT: chi phí được phân bổ qua secondary cost element. Primary CEs
  của sender được "rolled up" vào 1 secondary CE duy nhất ở receiver.
  Journal entry: DR secondary_account @receiver / CR secondary_account @sender
"""
from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from app.services.accounting_foundation_service import (
    create_cost_allocation_rule,
    run_cost_allocation,
)


def _make_rule(conn, rule_code: str, cycle_type: str, **kw):
    return create_cost_allocation_rule(
        conn,
        rule_code=rule_code,
        name=f"Rule {rule_code}",
        sender_cost_center=kw.get("sender", "OPS"),
        receiver_cost_center=kw.get("receiver", "FIN"),
        allocation_basis="PERCENTAGE",
        allocation_value=kw.get("value", Decimal("10")),
        created_by="finance@psp.vn",
        cost_element_account_code=kw.get("primary", "642"),
        secondary_cost_element_code=kw.get("secondary", "943"),
        cycle_type=cycle_type,
    )


class TestCycleTypeFieldStored:
    def test_distribution_rule_stored_with_correct_type(self, conn):
        code = f"R-DIST-{uuid4().hex[:6]}"
        _make_rule(conn, code, "DISTRIBUTION")
        row = conn.execute(
            "SELECT cycle_type FROM cost_allocation_rules WHERE rule_code = ?",
            [code],
        ).fetchone()
        assert row[0] == "DISTRIBUTION"

    def test_assessment_rule_stored_with_correct_type(self, conn):
        code = f"R-ASMT-{uuid4().hex[:6]}"
        _make_rule(conn, code, "ASSESSMENT")
        row = conn.execute(
            "SELECT cycle_type FROM cost_allocation_rules WHERE rule_code = ?",
            [code],
        ).fetchone()
        assert row[0] == "ASSESSMENT"

    def test_default_cycle_type_is_distribution(self, conn):
        code = f"R-DEFAULT-{uuid4().hex[:6]}"
        create_cost_allocation_rule(
            conn, rule_code=code, name="Default test",
            sender_cost_center="OPS", receiver_cost_center="FIN",
            allocation_basis="PERCENTAGE", allocation_value=Decimal("10"),
            created_by="finance@psp.vn",
        )
        row = conn.execute(
            "SELECT cycle_type FROM cost_allocation_rules WHERE rule_code = ?",
            [code],
        ).fetchone()
        assert row[0] == "DISTRIBUTION"

    def test_invalid_cycle_type_rejected(self, conn):
        with pytest.raises(ValueError, match="DISTRIBUTION|ASSESSMENT"):
            _make_rule(conn, f"R-BAD-{uuid4().hex[:6]}", "INVALID_TYPE")


class TestDistributionPostsPrimaryAccount:
    def test_distribution_je_uses_primary_account(self, conn):
        code = f"DIST-{uuid4().hex[:6]}"
        _make_rule(conn, code, "DISTRIBUTION", primary="641", secondary="943",
                    value=Decimal("100"))
        result = run_cost_allocation(
            conn, rule_code=code, period_name="2026-05",
            base_amount=Decimal("1000000"), run_by="finance@psp.vn",
        )
        assert result["cycle_type"] == "DISTRIBUTION"
        je_id = result["journal_entry_id"]
        rows = conn.execute(
            """
            SELECT a.code, jl.debit, jl.credit
            FROM journal_lines jl JOIN accounts a ON a.id = jl.account_id
            WHERE jl.entry_id = ? ORDER BY a.code
            """,
            [je_id],
        ).fetchall()
        # Both lines should use the PRIMARY account (641)
        for code_, dr, cr in rows:
            assert code_ == "641", f"DISTRIBUTION must use primary account 641, got {code_}"

    def test_distribution_reference_prefix(self, conn):
        code = f"DIST-REF-{uuid4().hex[:6]}"
        _make_rule(conn, code, "DISTRIBUTION", value=Decimal("100"))
        result = run_cost_allocation(
            conn, rule_code=code, period_name="2026-05",
            base_amount=Decimal("500000"), run_by="finance@psp.vn",
        )
        row = conn.execute(
            "SELECT reference FROM journal_entries WHERE id = ?",
            [result["journal_entry_id"]],
        ).fetchone()
        assert row[0].startswith("CO-DIST-")


class TestAssessmentPostsSecondaryAccount:
    def test_assessment_je_uses_secondary_account(self, conn):
        code = f"ASMT-{uuid4().hex[:6]}"
        _make_rule(conn, code, "ASSESSMENT", primary="641", secondary="943",
                    value=Decimal("100"))
        result = run_cost_allocation(
            conn, rule_code=code, period_name="2026-05",
            base_amount=Decimal("2000000"), run_by="finance@psp.vn",
        )
        assert result["cycle_type"] == "ASSESSMENT"
        je_id = result["journal_entry_id"]
        rows = conn.execute(
            """
            SELECT a.code FROM journal_lines jl
            JOIN accounts a ON a.id = jl.account_id
            WHERE jl.entry_id = ?
            """,
            [je_id],
        ).fetchall()
        # Both lines should use SECONDARY account (943)
        for (code_,) in rows:
            assert code_ == "943", f"ASSESSMENT must use secondary account 943, got {code_}"

    def test_assessment_reference_prefix(self, conn):
        code = f"ASMT-REF-{uuid4().hex[:6]}"
        _make_rule(conn, code, "ASSESSMENT", value=Decimal("100"))
        result = run_cost_allocation(
            conn, rule_code=code, period_name="2026-05",
            base_amount=Decimal("500000"), run_by="finance@psp.vn",
        )
        row = conn.execute(
            "SELECT reference FROM journal_entries WHERE id = ?",
            [result["journal_entry_id"]],
        ).fetchone()
        assert row[0].startswith("CO-ASMT-")


class TestBothCyclesBalanced:
    def test_distribution_je_dr_equals_cr(self, conn):
        code = f"BAL-DIST-{uuid4().hex[:6]}"
        _make_rule(conn, code, "DISTRIBUTION", value=Decimal("50"))
        result = run_cost_allocation(
            conn, rule_code=code, period_name="2026-05",
            base_amount=Decimal("4000000"), run_by="finance@psp.vn",
        )
        totals = conn.execute(
            "SELECT SUM(debit), SUM(credit) FROM journal_lines WHERE entry_id = ?",
            [result["journal_entry_id"]],
        ).fetchone()
        assert abs(totals[0] - totals[1]) < 0.01

    def test_assessment_je_dr_equals_cr(self, conn):
        code = f"BAL-ASMT-{uuid4().hex[:6]}"
        _make_rule(conn, code, "ASSESSMENT", value=Decimal("75"))
        result = run_cost_allocation(
            conn, rule_code=code, period_name="2026-05",
            base_amount=Decimal("8000000"), run_by="finance@psp.vn",
        )
        totals = conn.execute(
            "SELECT SUM(debit), SUM(credit) FROM journal_lines WHERE entry_id = ?",
            [result["journal_entry_id"]],
        ).fetchone()
        assert abs(totals[0] - totals[1]) < 0.01

    def test_assessment_allocated_amount_correct(self, conn):
        code = f"AMT-{uuid4().hex[:6]}"
        _make_rule(conn, code, "ASSESSMENT", value=Decimal("25"))
        # 25% × 4M = 1M
        result = run_cost_allocation(
            conn, rule_code=code, period_name="2026-05",
            base_amount=Decimal("4000000"), run_by="finance@psp.vn",
        )
        assert result["allocated_amount"] == Decimal("1000000.00")


class TestCycleIdentityPreservation:
    def test_distribution_preserves_primary_ce_through_account(self, conn):
        """DISTRIBUTION: dùng primary CE (641 Marketing). Identity preserved."""
        code = f"PRES-{uuid4().hex[:6]}"
        _make_rule(conn, code, "DISTRIBUTION", primary="641", value=Decimal("100"))
        result = run_cost_allocation(
            conn, rule_code=code, period_name="2026-05",
            base_amount=Decimal("3000000"), run_by="finance@psp.vn",
        )
        codes = conn.execute(
            "SELECT DISTINCT a.code FROM journal_lines jl "
            "JOIN accounts a ON a.id = jl.account_id WHERE jl.entry_id = ?",
            [result["journal_entry_id"]],
        ).fetchall()
        assert {c[0] for c in codes} == {"641"}

    def test_assessment_rolls_up_to_secondary_loses_primary_identity(self, conn):
        """ASSESSMENT: primary 641 bị gộp vào secondary 943. Mất identity."""
        code = f"ROLL-{uuid4().hex[:6]}"
        _make_rule(conn, code, "ASSESSMENT", primary="641", secondary="943",
                    value=Decimal("100"))
        result = run_cost_allocation(
            conn, rule_code=code, period_name="2026-05",
            base_amount=Decimal("3000000"), run_by="finance@psp.vn",
        )
        codes = conn.execute(
            "SELECT DISTINCT a.code FROM journal_lines jl "
            "JOIN accounts a ON a.id = jl.account_id WHERE jl.entry_id = ?",
            [result["journal_entry_id"]],
        ).fetchall()
        # 641 (primary) does NOT appear; only 943 (secondary)
        assert {c[0] for c in codes} == {"943"}
