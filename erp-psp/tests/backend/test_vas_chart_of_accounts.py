"""Vietnam VAS Chart of Accounts (QĐ 200/2014/TT-BTC) — full coverage tests.

Mở rộng từ ~28 accounts → ~70+ accounts theo VAS Decision 200/2014.
"""
from __future__ import annotations

import pytest

from app.services.ledger_service import _vas_mapping_for_account


class TestVASChartCoverage:
    def test_total_account_count_at_least_60(self, conn):
        count = conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
        assert count >= 60, f"Expected at least 60 accounts, got {count}"

    def test_all_vas_groups_present(self, conn):
        """Mỗi nhóm 1, 2, 3, 4, 5, 6, 7, 8, 9 phải có ít nhất 1 account."""
        rows = conn.execute(
            """
            SELECT SUBSTR(code, 1, 1) AS grp, COUNT(*)
            FROM accounts WHERE is_active = TRUE
            GROUP BY grp ORDER BY grp
            """
        ).fetchall()
        groups = {row[0] for row in rows}
        for expected in ["1", "2", "3", "4", "5", "6", "7", "8", "9"]:
            assert expected in groups, f"VAS group {expected} không có account nào"

    def test_required_current_assets_exist(self, conn):
        # 1111 (Tiền mặt) is the detailed sub-account for cash group 111
        for code in ["1111", "112", "131", "133", "141", "151", "152", "156"]:
            row = conn.execute("SELECT 1 FROM accounts WHERE code = ?", [code]).fetchone()
            assert row is not None, f"Missing required current asset account {code}"

    def test_required_long_term_assets_exist(self, conn):
        for code in ["213", "214", "221", "222", "242"]:
            row = conn.execute("SELECT 1 FROM accounts WHERE code = ?", [code]).fetchone()
            assert row is not None, f"Missing required long-term asset {code}"

    def test_required_liabilities_exist(self, conn):
        for code in ["311", "331", "333", "334", "335", "338", "341", "352"]:
            row = conn.execute("SELECT 1 FROM accounts WHERE code = ?", [code]).fetchone()
            assert row is not None, f"Missing required liability {code}"

    def test_required_equity_accounts_exist(self, conn):
        for code in ["411", "412", "413", "414", "418", "419", "421"]:
            row = conn.execute("SELECT 1 FROM accounts WHERE code = ?", [code]).fetchone()
            assert row is not None, f"Missing required equity account {code}"

    def test_required_revenue_accounts_exist(self, conn):
        for code in ["511", "512", "515", "521", "711"]:
            row = conn.execute("SELECT 1 FROM accounts WHERE code = ?", [code]).fetchone()
            assert row is not None, f"Missing required revenue account {code}"

    def test_required_cost_accounts_exist(self, conn):
        for code in ["621", "622", "627", "632", "635", "641", "642", "8211", "8212", "911"]:
            row = conn.execute("SELECT 1 FROM accounts WHERE code = ?", [code]).fetchone()
            assert row is not None, f"Missing required cost account {code}"


class TestVASNormalBalances:
    def test_asset_accounts_have_debit_normal_balance(self, conn):
        rows = conn.execute(
            "SELECT code, normal_balance FROM accounts WHERE account_type = 'ASSET' AND is_active = TRUE"
        ).fetchall()
        for code, nb in rows:
            # 214 (accumulated depreciation) and 2141 are contra-asset → CREDIT
            if code in ("214", "2141"):
                assert nb == "CREDIT", f"Contra-asset {code} should be CREDIT"
            else:
                assert nb == "DEBIT", f"Asset {code} should be DEBIT, got {nb}"

    def test_liability_accounts_have_credit_normal_balance(self, conn):
        rows = conn.execute(
            "SELECT code, normal_balance FROM accounts WHERE account_type = 'LIABILITY' AND is_active = TRUE"
        ).fetchall()
        for code, nb in rows:
            assert nb == "CREDIT", f"Liability {code} should be CREDIT, got {nb}"

    def test_equity_accounts_have_credit_normal_balance(self, conn):
        rows = conn.execute(
            "SELECT code, normal_balance FROM accounts WHERE account_type = 'EQUITY' AND is_active = TRUE"
        ).fetchall()
        for code, nb in rows:
            # 419 Cổ phiếu quỹ (treasury stock) is contra-equity → DEBIT
            if code == "419":
                assert nb == "DEBIT", "Treasury stock 419 should be DEBIT (contra-equity)"
            else:
                assert nb == "CREDIT", f"Equity {code} should be CREDIT, got {nb}"

    def test_revenue_accounts_have_credit_except_contra(self, conn):
        rows = conn.execute(
            "SELECT code, normal_balance FROM accounts WHERE account_type = 'REVENUE' AND is_active = TRUE"
        ).fetchall()
        for code, nb in rows:
            # 521 (giảm trừ doanh thu) is contra-revenue → DEBIT
            if code == "521":
                assert nb == "DEBIT", "Sales reduction 521 should be DEBIT (contra-revenue)"
            else:
                assert nb == "CREDIT", f"Revenue {code} should be CREDIT, got {nb}"


class TestVASMappingCorrectness:
    def test_cash_accounts_map_to_b01_dn_110(self):
        m = _vas_mapping_for_account("111", "ASSET")
        assert m["vas_code"].startswith("B01-DN-110")
        m = _vas_mapping_for_account("112", "ASSET")
        assert m["vas_code"].startswith("B01-DN-110")

    def test_inventory_accounts_map_to_b01_dn_140(self):
        for code in ["151", "152", "153", "156"]:
            m = _vas_mapping_for_account(code, "ASSET")
            assert m["vas_code"] == "B01-DN-140"

    def test_fixed_assets_map_to_b01_dn_220(self):
        m = _vas_mapping_for_account("2111", "ASSET")
        assert m["vas_code"] == "B01-DN-220"

    def test_long_term_investments_map_correctly(self):
        for code in ["221", "222", "228"]:
            m = _vas_mapping_for_account(code, "ASSET")
            assert m["vas_code"] == "B01-DN-250"

    def test_revenue_accounts_map_to_b02_dn_01(self):
        m = _vas_mapping_for_account("511", "REVENUE")
        assert m["vas_code"] == "B02-DN-01"

    def test_sales_reduction_maps_to_b02_dn_02(self):
        m = _vas_mapping_for_account("521", "REVENUE")
        assert m["vas_code"] == "B02-DN-02"

    def test_cost_of_goods_sold_maps_to_b02_dn_11(self):
        m = _vas_mapping_for_account("632", "EXPENSE")
        assert m["vas_code"] == "B02-DN-11"

    def test_selling_expenses_map_to_b02_dn_25(self):
        m = _vas_mapping_for_account("641", "EXPENSE")
        assert m["vas_code"] == "B02-DN-25"

    def test_admin_expenses_map_to_b02_dn_26(self):
        m = _vas_mapping_for_account("642", "EXPENSE")
        assert m["vas_code"] == "B02-DN-26"

    def test_corporate_income_tax_maps_to_b02_dn_51(self):
        m = _vas_mapping_for_account("8211", "EXPENSE")
        assert m["vas_code"] == "B02-DN-51"


class TestVASCashFlowSectionAssignments:
    def test_investing_accounts_section(self, conn):
        for code in ["2111", "213", "214", "121", "221", "222", "228", "128"]:
            row = conn.execute(
                "SELECT cash_flow_section FROM accounts WHERE code = ?", [code]
            ).fetchone()
            if row:
                assert row[0] == "INVESTING", f"{code} should be INVESTING, got {row[0]}"

    def test_financing_accounts_section(self, conn):
        for code in ["411", "412", "413", "414", "418", "419", "421", "311", "341", "343"]:
            row = conn.execute(
                "SELECT cash_flow_section FROM accounts WHERE code = ?", [code]
            ).fetchone()
            if row:
                assert row[0] == "FINANCING", f"{code} should be FINANCING, got {row[0]}"

    def test_operating_accounts_section(self, conn):
        # Revenue and most expense accounts → OPERATING
        for code in ["511", "512", "515", "521", "611", "612", "613", "621", "641", "642", "711"]:
            row = conn.execute(
                "SELECT cash_flow_section FROM accounts WHERE code = ?", [code]
            ).fetchone()
            if row:
                assert row[0] == "OPERATING", f"{code} should be OPERATING, got {row[0]}"

    def test_cash_accounts_section_is_none(self, conn):
        """Tài khoản tiền chính nó không thuộc section (nó LÀ cash)."""
        for code in ["111", "1111", "1121", "1122", "1123"]:
            row = conn.execute(
                "SELECT cash_flow_section FROM accounts WHERE code = ?", [code]
            ).fetchone()
            if row:
                assert row[0] == "NONE", f"Cash {code} should be NONE, got {row[0]}"
