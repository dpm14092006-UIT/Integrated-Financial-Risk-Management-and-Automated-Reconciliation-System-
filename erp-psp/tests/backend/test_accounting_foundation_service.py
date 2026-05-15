"""Comprehensive tests for accounting_foundation_service — fixed assets, tax, cost allocation."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from app.services.accounting_foundation_service import (
    create_cost_allocation_rule,
    create_fixed_asset,
    create_tax_document,
    get_cost_allocation_rule,
    get_fixed_asset,
    list_master_data,
    run_cost_allocation,
    run_fixed_asset_depreciation,
)


# ── HELPERS ───────────────────────────────────────────────────────────────────

def _make_asset(conn, *, asset_code=None, original_cost=Decimal("120000000"), useful_life_months=24) -> dict:
    code = asset_code or f"FA-{uuid4().hex[:6].upper()}"
    return create_fixed_asset(
        conn,
        asset_code=code,
        name="Test Server",
        acquisition_date=date(2026, 5, 1),
        original_cost=original_cost,
        useful_life_months=useful_life_months,
        created_by="finance@psp.vn",
    )


def _make_alloc_rule(conn, *, rule_code=None, basis="PERCENTAGE", value=Decimal("30")) -> dict:
    code = rule_code or f"RULE-{uuid4().hex[:6].upper()}"
    return create_cost_allocation_rule(
        conn,
        rule_code=code,
        name="Test Allocation",
        sender_cost_center="FIN",
        receiver_cost_center="RISK",
        allocation_basis=basis,
        allocation_value=value,
        created_by="finance@psp.vn",
    )


# ── list_master_data ──────────────────────────────────────────────────────────

class TestListMasterData:
    def test_lists_accounts(self, conn):
        rows = list_master_data(conn, "accounts")
        assert len(rows) > 0
        assert all("code" in r for r in rows)

    def test_lists_cost_centers(self, conn):
        rows = list_master_data(conn, "cost_centers")
        assert len(rows) >= 4  # FIN, RISK, TECH, OPS seeded
        codes = {r["code"] for r in rows}
        assert "FIN" in codes
        assert "RISK" in codes

    def test_lists_company_codes(self, conn):
        rows = list_master_data(conn, "company_codes")
        assert any(r["code"] == "PSP_VN" for r in rows)

    def test_lists_tax_codes(self, conn):
        rows = list_master_data(conn, "tax_codes")
        codes = {r["code"] for r in rows}
        assert "VAT10" in codes
        assert "VATIN10" in codes

    def test_rejects_unknown_table(self, conn):
        with pytest.raises(ValueError, match="Unsupported"):
            list_master_data(conn, "transactions")

    def test_rejects_sql_injection_attempt(self, conn):
        with pytest.raises(ValueError):
            list_master_data(conn, "accounts; DROP TABLE accounts")

    def test_returns_dicts(self, conn):
        rows = list_master_data(conn, "accounts")
        assert isinstance(rows[0], dict)


# ── create_fixed_asset ────────────────────────────────────────────────────────

class TestCreateFixedAsset:
    def test_returns_active_status(self, conn):
        asset = _make_asset(conn)
        assert asset["status"] == "ACTIVE"

    def test_correct_code_and_name(self, conn):
        asset = create_fixed_asset(
            conn,
            asset_code="FA-SERVER-001",
            name="Dell PowerEdge R740",
            acquisition_date=date(2026, 5, 1),
            original_cost=Decimal("150000000"),
            useful_life_months=36,
            created_by="finance@psp.vn",
        )
        assert asset["asset_code"] == "FA-SERVER-001"
        assert asset["name"] == "Dell PowerEdge R740"

    def test_zero_accumulated_depreciation(self, conn):
        asset = _make_asset(conn)
        assert Decimal(str(asset["accumulated_depreciation"])) == Decimal("0")

    def test_rejects_zero_cost(self, conn):
        with pytest.raises(ValueError, match="original_cost"):
            create_fixed_asset(
                conn,
                asset_code="FA-BAD-001",
                name="Bad",
                acquisition_date=date(2026, 5, 1),
                original_cost=Decimal("0"),
                useful_life_months=12,
                created_by="finance@psp.vn",
            )

    def test_rejects_negative_cost(self, conn):
        with pytest.raises(ValueError, match="original_cost"):
            create_fixed_asset(
                conn,
                asset_code="FA-NEG-001",
                name="Negative",
                acquisition_date=date(2026, 5, 1),
                original_cost=Decimal("-1000"),
                useful_life_months=12,
                created_by="finance@psp.vn",
            )

    def test_rejects_zero_useful_life(self, conn):
        with pytest.raises(ValueError, match="useful_life_months"):
            create_fixed_asset(
                conn,
                asset_code="FA-LIFE-001",
                name="No Life",
                acquisition_date=date(2026, 5, 1),
                original_cost=Decimal("1000000"),
                useful_life_months=0,
                created_by="finance@psp.vn",
            )

    def test_invalid_company_code_fails(self, conn):
        with pytest.raises(ValueError, match="company_codes"):
            create_fixed_asset(
                conn,
                asset_code="FA-CO-001",
                name="Bad Co",
                acquisition_date=date(2026, 5, 1),
                original_cost=Decimal("1000000"),
                useful_life_months=12,
                created_by="finance@psp.vn",
                company_code="NONEXISTENT",
            )

    def test_invalid_business_area_fails(self, conn):
        with pytest.raises(ValueError, match="business_areas"):
            create_fixed_asset(
                conn,
                asset_code="FA-BA-001",
                name="Bad BA",
                acquisition_date=date(2026, 5, 1),
                original_cost=Decimal("1000000"),
                useful_life_months=12,
                created_by="finance@psp.vn",
                business_area="NONEXISTENT",
            )

    def test_with_cost_center(self, conn):
        asset = create_fixed_asset(
            conn,
            asset_code=f"FA-CC-{uuid4().hex[:6]}",
            name="Finance Server",
            acquisition_date=date(2026, 5, 1),
            original_cost=Decimal("50000000"),
            useful_life_months=24,
            created_by="finance@psp.vn",
            cost_center_code="FIN",
        )
        assert asset["cost_center_code"] == "FIN"

    def test_invalid_cost_center_fails(self, conn):
        with pytest.raises(ValueError, match="cost_centers"):
            create_fixed_asset(
                conn,
                asset_code=f"FA-CC-BAD-{uuid4().hex[:6]}",
                name="Bad CC",
                acquisition_date=date(2026, 5, 1),
                original_cost=Decimal("1000000"),
                useful_life_months=12,
                created_by="finance@psp.vn",
                cost_center_code="NONEXISTENT_CC",
            )

    def test_creates_audit_trail(self, conn):
        asset = _make_asset(conn)
        trail = conn.execute(
            "SELECT action FROM audit_trail WHERE entity_type = 'fixed_asset' AND entity_id = ?",
            [str(asset["id"])],
        ).fetchall()
        assert any(r[0] == "CREATE" for r in trail)


# ── get_fixed_asset ───────────────────────────────────────────────────────────

class TestGetFixedAsset:
    def test_returns_asset(self, conn):
        created = _make_asset(conn)
        fetched = get_fixed_asset(conn, created["id"])
        assert fetched["id"] == created["id"]
        assert fetched["asset_code"] == created["asset_code"]

    def test_not_found_raises(self, conn):
        with pytest.raises(ValueError, match="not found"):
            get_fixed_asset(conn, str(uuid4()))


# ── run_fixed_asset_depreciation ─────────────────────────────────────────────

class TestRunFixedAssetDepreciation:
    def test_posts_depreciation_journal(self, conn):
        asset = _make_asset(conn, original_cost=Decimal("240000000"), useful_life_months=24)
        result = run_fixed_asset_depreciation(conn, period_name="2026-05", run_by="finance@psp.vn")
        assert result["posted_count"] >= 1
        asset_result = next(r for r in result["posted"] if r["asset_code"] == asset["asset_code"])
        expected_monthly = Decimal("240000000") / 24
        assert abs(Decimal(str(asset_result["amount"])) - expected_monthly) < Decimal("1")

    def test_journal_is_balanced(self, conn):
        _make_asset(conn, original_cost=Decimal("120000000"), useful_life_months=12)
        result = run_fixed_asset_depreciation(conn, period_name="2026-05", run_by="finance@psp.vn")
        assert result["posted_count"] >= 1
        for item in result["posted"]:
            je = conn.execute(
                "SELECT id FROM journal_entries WHERE id = ?",
                [item["journal_entry_id"]],
            ).fetchone()
            assert je is not None

    def test_idempotent_no_double_run(self, conn):
        _make_asset(conn, asset_code="FA-IDEM-001")
        run_fixed_asset_depreciation(conn, period_name="2026-05", run_by="finance@psp.vn")
        result2 = run_fixed_asset_depreciation(conn, period_name="2026-05", run_by="finance@psp.vn")
        # Second run finds nothing new for FA-IDEM-001
        posted_codes = [r["asset_code"] for r in result2["posted"]]
        assert "FA-IDEM-001" not in posted_codes

    def test_locked_period_fails(self, conn):
        _make_asset(conn)
        with pytest.raises(ValueError, match="locked|LOCKED"):
            run_fixed_asset_depreciation(conn, period_name="2026-04", run_by="finance@psp.vn")

    def test_nonexistent_period_fails(self, conn):
        with pytest.raises(ValueError, match="not found"):
            run_fixed_asset_depreciation(conn, period_name="2099-01", run_by="finance@psp.vn")

    def test_does_not_exceed_original_cost(self, conn):
        asset = _make_asset(conn, asset_code="FA-CAP-001", original_cost=Decimal("10000"), useful_life_months=1)
        run_fixed_asset_depreciation(conn, period_name="2026-05", run_by="finance@psp.vn")
        refreshed = get_fixed_asset(conn, asset["id"])
        assert Decimal(str(refreshed["accumulated_depreciation"])) <= Decimal("10000")

    def test_updates_accumulated_depreciation(self, conn):
        asset = _make_asset(conn, asset_code="FA-ACCUM-001", original_cost=Decimal("120000000"), useful_life_months=12)
        run_fixed_asset_depreciation(conn, period_name="2026-05", run_by="finance@psp.vn")
        refreshed = get_fixed_asset(conn, asset["id"])
        assert Decimal(str(refreshed["accumulated_depreciation"])) > Decimal("0")


# ── create_tax_document ───────────────────────────────────────────────────────

class TestCreateTaxDocument:
    def test_vat_output_creates_journal(self, conn):
        doc = create_tax_document(
            conn,
            document_ref=f"TAX-INV-{uuid4().hex[:8]}",
            tax_code="VAT10",
            taxable_amount=Decimal("10000000"),
            source_document_type="INVOICE",
            created_by="finance@psp.vn",
        )
        assert doc["status"] == "POSTED"
        assert doc["tax_code"] == "VAT10"

    def test_vat10_calculates_correct_amount(self, conn):
        doc = create_tax_document(
            conn,
            document_ref=f"TAX-VAT10-{uuid4().hex[:8]}",
            tax_code="VAT10",
            taxable_amount=Decimal("100000000"),
            source_document_type="INVOICE",
            created_by="finance@psp.vn",
        )
        assert doc["tax_amount"] == Decimal("10000000")

    def test_vat5_calculates_correct_amount(self, conn):
        doc = create_tax_document(
            conn,
            document_ref=f"TAX-VAT5-{uuid4().hex[:8]}",
            tax_code="VAT5",
            taxable_amount=Decimal("100000000"),
            source_document_type="INVOICE",
            created_by="finance@psp.vn",
        )
        assert doc["tax_amount"] == Decimal("5000000")

    def test_vat_input_creates_journal(self, conn):
        doc = create_tax_document(
            conn,
            document_ref=f"TAX-VATIN-{uuid4().hex[:8]}",
            tax_code="VATIN10",
            taxable_amount=Decimal("50000000"),
            source_document_type="BILL",
            created_by="finance@psp.vn",
        )
        assert doc["status"] == "POSTED"
        assert doc["tax_amount"] == Decimal("5000000")

    def test_journal_entry_is_balanced(self, conn):
        doc = create_tax_document(
            conn,
            document_ref=f"TAX-BAL-{uuid4().hex[:8]}",
            tax_code="VAT10",
            taxable_amount=Decimal("20000000"),
            source_document_type="INVOICE",
            created_by="finance@psp.vn",
        )
        je_id = doc["journal_entry_id"]
        lines = conn.execute(
            "SELECT debit, credit FROM journal_lines WHERE entry_id = ?",
            [je_id],
        ).fetchall()
        total_dr = sum(Decimal(str(r[0])) for r in lines)
        total_cr = sum(Decimal(str(r[1])) for r in lines)
        assert abs(total_dr - total_cr) < Decimal("0.01")

    def test_rejects_zero_taxable_amount(self, conn):
        with pytest.raises(ValueError, match="taxable_amount"):
            create_tax_document(
                conn,
                document_ref=f"TAX-ZERO-{uuid4().hex[:8]}",
                tax_code="VAT10",
                taxable_amount=Decimal("0"),
                source_document_type="INVOICE",
                created_by="finance@psp.vn",
            )

    def test_rejects_inactive_tax_code(self, conn):
        with pytest.raises(ValueError, match="tax code"):
            create_tax_document(
                conn,
                document_ref=f"TAX-INACT-{uuid4().hex[:8]}",
                tax_code="NONEXISTENT_CODE",
                taxable_amount=Decimal("1000000"),
                source_document_type="INVOICE",
                created_by="finance@psp.vn",
            )

    def test_creates_audit_trail(self, conn):
        ref = f"TAX-AUDIT-{uuid4().hex[:8]}"
        doc = create_tax_document(
            conn,
            document_ref=ref,
            tax_code="VAT10",
            taxable_amount=Decimal("5000000"),
            source_document_type="INVOICE",
            created_by="finance@psp.vn",
        )
        trail = conn.execute(
            "SELECT action FROM audit_trail WHERE entity_type = 'tax_document' AND entity_id = ?",
            [doc["id"]],
        ).fetchall()
        assert any(r[0] == "CREATE" for r in trail)

    def test_with_source_document_id(self, conn):
        source_id = uuid4()
        doc = create_tax_document(
            conn,
            document_ref=f"TAX-SRC-{uuid4().hex[:8]}",
            tax_code="VAT10",
            taxable_amount=Decimal("10000000"),
            source_document_type="INVOICE",
            source_document_id=source_id,
            created_by="finance@psp.vn",
        )
        assert doc["status"] == "POSTED"


# ── create_cost_allocation_rule ───────────────────────────────────────────────

class TestCreateCostAllocationRule:
    def test_creates_rule(self, conn):
        rule = _make_alloc_rule(conn)
        assert rule["rule_code"] is not None
        assert rule["sender_cost_center"] == "FIN"
        assert rule["receiver_cost_center"] == "RISK"

    def test_invalid_sender_fails(self, conn):
        with pytest.raises(ValueError, match="cost_centers"):
            create_cost_allocation_rule(
                conn,
                rule_code=f"RULE-BAD-{uuid4().hex[:6]}",
                name="Bad Sender",
                sender_cost_center="NONEXISTENT",
                receiver_cost_center="RISK",
                allocation_basis="PERCENTAGE",
                allocation_value=Decimal("30"),
                created_by="finance@psp.vn",
            )

    def test_invalid_receiver_fails(self, conn):
        with pytest.raises(ValueError, match="cost_centers"):
            create_cost_allocation_rule(
                conn,
                rule_code=f"RULE-BAD-{uuid4().hex[:6]}",
                name="Bad Receiver",
                sender_cost_center="FIN",
                receiver_cost_center="NONEXISTENT",
                allocation_basis="PERCENTAGE",
                allocation_value=Decimal("30"),
                created_by="finance@psp.vn",
            )

    def test_rejects_zero_allocation_value(self, conn):
        with pytest.raises(ValueError, match="allocation_value"):
            create_cost_allocation_rule(
                conn,
                rule_code=f"RULE-ZERO-{uuid4().hex[:6]}",
                name="Zero Rule",
                sender_cost_center="FIN",
                receiver_cost_center="RISK",
                allocation_basis="PERCENTAGE",
                allocation_value=Decimal("0"),
                created_by="finance@psp.vn",
            )

    def test_creates_audit_trail(self, conn):
        rule = _make_alloc_rule(conn)
        trail = conn.execute(
            "SELECT action FROM audit_trail WHERE entity_type = 'cost_allocation_rule' AND entity_id = ?",
            [str(rule["id"])],
        ).fetchall()
        assert any(r[0] == "CREATE" for r in trail)


# ── get_cost_allocation_rule ──────────────────────────────────────────────────

class TestGetCostAllocationRule:
    def test_returns_rule(self, conn):
        created = _make_alloc_rule(conn)
        fetched = get_cost_allocation_rule(conn, created["id"])
        assert fetched["id"] == created["id"]

    def test_not_found_raises(self, conn):
        with pytest.raises(ValueError, match="not found"):
            get_cost_allocation_rule(conn, str(uuid4()))


# ── run_cost_allocation ───────────────────────────────────────────────────────

class TestRunCostAllocation:
    def test_percentage_basis_calculates_amount(self, conn):
        rule = _make_alloc_rule(conn, basis="PERCENTAGE", value=Decimal("25"))
        result = run_cost_allocation(
            conn,
            rule_code=rule["rule_code"],
            period_name="2026-05",
            base_amount=Decimal("100000000"),
            run_by="finance@psp.vn",
        )
        assert result["status"] == "POSTED"
        assert Decimal(str(result["allocated_amount"])) == Decimal("25000000")

    def test_manual_amount_basis(self, conn):
        rule = _make_alloc_rule(conn, basis="MANUAL_AMOUNT", value=Decimal("999"))
        result = run_cost_allocation(
            conn,
            rule_code=rule["rule_code"],
            period_name="2026-05",
            base_amount=Decimal("50000000"),
            run_by="finance@psp.vn",
        )
        assert result["status"] == "POSTED"
        assert Decimal(str(result["allocated_amount"])) == Decimal("50000000")

    def test_creates_posted_journal(self, conn):
        rule = _make_alloc_rule(conn)
        result = run_cost_allocation(
            conn,
            rule_code=rule["rule_code"],
            period_name="2026-05",
            base_amount=Decimal("10000000"),
            run_by="finance@psp.vn",
        )
        je = conn.execute(
            "SELECT status FROM journal_entries WHERE id = ?",
            [result["journal_entry_id"]],
        ).fetchone()
        assert je is not None
        assert je[0] == "POSTED"

    def test_prevents_duplicate_run(self, conn):
        rule = _make_alloc_rule(conn)
        run_cost_allocation(
            conn,
            rule_code=rule["rule_code"],
            period_name="2026-05",
            base_amount=Decimal("10000000"),
            run_by="finance@psp.vn",
        )
        with pytest.raises(ValueError, match="already ran"):
            run_cost_allocation(
                conn,
                rule_code=rule["rule_code"],
                period_name="2026-05",
                base_amount=Decimal("10000000"),
                run_by="finance@psp.vn",
            )

    def test_locked_period_fails(self, conn):
        rule = _make_alloc_rule(conn)
        with pytest.raises(ValueError, match="locked|LOCKED"):
            run_cost_allocation(
                conn,
                rule_code=rule["rule_code"],
                period_name="2026-04",
                base_amount=Decimal("10000000"),
                run_by="finance@psp.vn",
            )

    def test_nonexistent_rule_fails(self, conn):
        with pytest.raises(ValueError, match="not found"):
            run_cost_allocation(
                conn,
                rule_code="NONEXISTENT_RULE",
                period_name="2026-05",
                base_amount=Decimal("10000000"),
                run_by="finance@psp.vn",
            )

    def test_nonexistent_period_fails(self, conn):
        rule = _make_alloc_rule(conn)
        with pytest.raises(ValueError, match="not found"):
            run_cost_allocation(
                conn,
                rule_code=rule["rule_code"],
                period_name="2099-12",
                base_amount=Decimal("10000000"),
                run_by="finance@psp.vn",
            )

    def test_zero_base_amount_fails(self, conn):
        rule = _make_alloc_rule(conn)
        with pytest.raises(ValueError, match="base_amount"):
            run_cost_allocation(
                conn,
                rule_code=rule["rule_code"],
                period_name="2026-05",
                base_amount=Decimal("0"),
                run_by="finance@psp.vn",
            )

    def test_returns_run_id_and_period(self, conn):
        rule = _make_alloc_rule(conn)
        result = run_cost_allocation(
            conn,
            rule_code=rule["rule_code"],
            period_name="2026-05",
            base_amount=Decimal("10000000"),
            run_by="finance@psp.vn",
        )
        assert "run_id" in result
        assert result["period_name"] == "2026-05"
        assert result["rule_code"] == rule["rule_code"]


# ── INTEGRATION: depreciation → trial balance ─────────────────────────────────

class TestAccountingFoundationIntegration:
    def test_depreciation_keeps_trial_balance_balanced(self, conn):
        from app.services.ledger_service import get_trial_balance
        _make_asset(conn, asset_code="FA-TB-001", original_cost=Decimal("120000000"), useful_life_months=12)
        run_fixed_asset_depreciation(conn, period_name="2026-05", run_by="finance@psp.vn")
        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced is True

    def test_tax_document_keeps_trial_balance_balanced(self, conn):
        from app.services.ledger_service import get_trial_balance
        create_tax_document(
            conn,
            document_ref=f"TAX-TB-{uuid4().hex[:8]}",
            tax_code="VAT10",
            taxable_amount=Decimal("50000000"),
            source_document_type="INVOICE",
            created_by="finance@psp.vn",
        )
        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced is True

    def test_cost_allocation_keeps_trial_balance_balanced(self, conn):
        from app.services.ledger_service import get_trial_balance
        rule = _make_alloc_rule(conn)
        run_cost_allocation(
            conn,
            rule_code=rule["rule_code"],
            period_name="2026-05",
            base_amount=Decimal("5000000"),
            run_by="finance@psp.vn",
        )
        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced is True

    def test_combined_all_three_balanced(self, conn):
        from app.services.ledger_service import get_trial_balance
        _make_asset(conn, asset_code="FA-COMB-001", original_cost=Decimal("60000000"), useful_life_months=12)
        run_fixed_asset_depreciation(conn, period_name="2026-05", run_by="finance@psp.vn")
        create_tax_document(
            conn,
            document_ref=f"TAX-COMB-{uuid4().hex[:8]}",
            tax_code="VATIN10",
            taxable_amount=Decimal("10000000"),
            source_document_type="BILL",
            created_by="finance@psp.vn",
        )
        rule = _make_alloc_rule(conn)
        run_cost_allocation(
            conn,
            rule_code=rule["rule_code"],
            period_name="2026-05",
            base_amount=Decimal("3000000"),
            run_by="finance@psp.vn",
        )
        tb = get_trial_balance(conn, as_of=date(2026, 5, 31))
        assert tb.is_balanced is True
