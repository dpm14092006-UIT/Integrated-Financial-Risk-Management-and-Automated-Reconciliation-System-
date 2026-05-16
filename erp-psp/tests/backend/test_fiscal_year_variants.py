"""Fiscal Year Variant tests (SAP K4/V3/V6/V9).

K4 = Calendar Year (Jan-Dec)
V3 = Fiscal Year Apr-Mar (Japan, India)
V6 = Fiscal Year Jul-Jun (Australia)
V9 = Fiscal Year Oct-Sep (US Federal)
"""
from __future__ import annotations

import pytest


class TestFiscalYearVariantMaster:
    def test_all_4_variants_seeded(self, conn):
        rows = conn.execute(
            "SELECT code, start_month, number_of_periods FROM fiscal_year_variants ORDER BY code"
        ).fetchall()
        variants = {r[0]: (r[1], r[2]) for r in rows}
        assert "K4" in variants and variants["K4"] == (1, 12)
        assert "V3" in variants and variants["V3"] == (4, 12)
        assert "V6" in variants and variants["V6"] == (7, 12)
        assert "V9" in variants and variants["V9"] == (10, 12)

    def test_k4_is_calendar_year(self, conn):
        row = conn.execute(
            "SELECT name, start_month FROM fiscal_year_variants WHERE code = 'K4'"
        ).fetchone()
        assert "Calendar" in row[0]
        assert row[1] == 1


class TestCompanyCodeFiscalVariantAssignment:
    def test_psp_vn_default_to_k4(self, conn):
        row = conn.execute(
            "SELECT fiscal_year_variant FROM company_codes WHERE code = 'PSP_VN'"
        ).fetchone()
        assert row is not None
        assert row[0] == "K4"

    def test_can_assign_v3_to_company(self, conn):
        # Create a hypothetical Japanese subsidiary
        conn.execute(
            """
            INSERT INTO company_codes (code, name, country, currency, fiscal_year_variant, is_active, created_at)
            VALUES ('PSP_JP', 'PSP Japan', 'JP', 'JPY', 'V3', TRUE, CURRENT_TIMESTAMP)
            """
        )
        row = conn.execute(
            "SELECT fiscal_year_variant FROM company_codes WHERE code = 'PSP_JP'"
        ).fetchone()
        assert row[0] == "V3"


class TestFiscalPeriodVariantTagging:
    def test_existing_periods_tagged_k4(self, conn):
        rows = conn.execute(
            "SELECT variant_code FROM fiscal_periods"
        ).fetchall()
        assert len(rows) > 0
        for row in rows:
            assert row[0] == "K4", f"Period should be K4 by default, got {row[0]}"

    def test_periods_have_period_number_and_fiscal_year(self, conn):
        rows = conn.execute(
            "SELECT period_name, period_number, fiscal_year FROM fiscal_periods ORDER BY period_name"
        ).fetchall()
        assert len(rows) > 0
        for period_name, period_number, fiscal_year in rows:
            assert period_number is not None, f"Period {period_name} missing period_number"
            assert fiscal_year is not None, f"Period {period_name} missing fiscal_year"
            # Period name "2026-05" → fiscal_year=2026, period_number=5
            expected_year = int(period_name[:4])
            expected_pnum = int(period_name[5:7])
            assert fiscal_year == expected_year
            assert period_number == expected_pnum

    def test_period_2026_05_calendar_variant_is_month_5(self, conn):
        row = conn.execute(
            "SELECT period_number FROM fiscal_periods WHERE period_name = '2026-05' AND variant_code = 'K4'"
        ).fetchone()
        assert row is not None
        assert row[0] == 5

    def test_period_2026_01_calendar_variant_is_month_1(self, conn):
        row = conn.execute(
            "SELECT period_number FROM fiscal_periods WHERE period_name = '2026-01' AND variant_code = 'K4'"
        ).fetchone()
        assert row is not None
        assert row[0] == 1


class TestVariantPeriodMapping:
    def test_calendar_variant_starts_at_month_1(self, conn):
        row = conn.execute(
            "SELECT start_month FROM fiscal_year_variants WHERE code = 'K4'"
        ).fetchone()
        assert row[0] == 1

    def test_japan_variant_starts_at_month_4(self, conn):
        row = conn.execute(
            "SELECT start_month FROM fiscal_year_variants WHERE code = 'V3'"
        ).fetchone()
        assert row[0] == 4

    def test_australia_variant_starts_at_month_7(self, conn):
        row = conn.execute(
            "SELECT start_month FROM fiscal_year_variants WHERE code = 'V6'"
        ).fetchone()
        assert row[0] == 7

    def test_us_fed_variant_starts_at_month_10(self, conn):
        row = conn.execute(
            "SELECT start_month FROM fiscal_year_variants WHERE code = 'V9'"
        ).fetchone()
        assert row[0] == 10
