"""Cash Flow Statement (VAS B03-DN) — Operating / Investing / Financing.

Tests:
1. Operating: thu phí giao dịch (DR bank, CR revenue 511) → Operating inflow
2. Operating: trả phí ngân hàng (DR expense 613, CR bank) → Operating outflow
3. Investing: mua tài sản cố định (DR 2111, CR bank) → Investing outflow
4. Investing: thanh lý đầu tư (DR bank, CR 121) → Investing inflow
5. Financing: góp vốn (DR bank, CR 411) → Financing inflow
6. Financing: vay dài hạn (DR bank, CR 341) → Financing inflow
7. Financing: trả nợ gốc (DR 311, CR bank) → Financing outflow
8. Net cash flow = sum 3 sections
9. Reconciliation: tổng net = thay đổi số dư tiền trong kỳ
10. Cash flow within period filter
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.schemas.ledger import JournalEntryCreate, JournalLineCreate
from app.services.ledger_service import (
    create_draft,
    approve_journal,
    get_cash_flow_statement,
)

from .conftest import get_account_id


def _post_je(
    conn,
    dr_code: str,
    cr_code: str,
    amount: Decimal,
    entry_date: date,
    reference: str,
    *,
    created_by: str = "finance@psp.vn",
    approved_by: str = "chief@psp.vn",
):
    """Create a balanced DRAFT journal entry and approve it → POSTED."""
    dr_id = get_account_id(conn, dr_code)
    cr_id = get_account_id(conn, cr_code)
    entry = JournalEntryCreate(
        entry_date=entry_date,
        reference=reference,
        description=f"CF test {reference}",
        created_by=created_by,
        lines=[
            JournalLineCreate(
                account_id=dr_id, debit=amount, credit=Decimal("0"),
                currency="VND", exchange_rate=Decimal("1"), memo=f"DR {dr_code}",
            ),
            JournalLineCreate(
                account_id=cr_id, debit=Decimal("0"), credit=amount,
                currency="VND", exchange_rate=Decimal("1"), memo=f"CR {cr_code}",
            ),
        ],
    )
    draft = create_draft(conn, entry, created_by=created_by)
    return approve_journal(conn, draft.id, approved_by=approved_by)


class TestCashFlowOperating:
    def test_revenue_recognition_appears_in_operating_inflow(self, conn):
        _post_je(conn, "1121", "511", Decimal("10000000"),
                 date(2026, 5, 10), "CF-OP-INFLOW-001")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        assert cf.total_operating == Decimal("10000000")
        codes = {l.code for l in cf.operating}
        assert "511" in codes

    def test_expense_payment_appears_in_operating_outflow(self, conn):
        _post_je(conn, "613", "1121", Decimal("2000000"),
                 date(2026, 5, 11), "CF-OP-OUTFLOW-001")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        # Bank decreased → outflow negative
        assert cf.total_operating == Decimal("-2000000")

    def test_combined_operating_inflow_minus_outflow(self, conn):
        _post_je(conn, "1121", "511", Decimal("10000000"),
                 date(2026, 5, 10), "CF-OP-MIX-1")
        _post_je(conn, "613", "1121", Decimal("3000000"),
                 date(2026, 5, 12), "CF-OP-MIX-2")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        assert cf.total_operating == Decimal("7000000")


class TestCashFlowInvesting:
    def test_buying_fixed_asset_is_investing_outflow(self, conn):
        _post_je(conn, "2111", "1121", Decimal("50000000"),
                 date(2026, 5, 15), "CF-INV-BUY-FA")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        assert cf.total_investing == Decimal("-50000000")
        codes = {l.code for l in cf.investing}
        assert "2111" in codes

    def test_buying_short_term_investment_is_investing_outflow(self, conn):
        _post_je(conn, "121", "1121", Decimal("20000000"),
                 date(2026, 5, 16), "CF-INV-BUY-ST")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        assert cf.total_investing == Decimal("-20000000")

    def test_selling_investment_is_investing_inflow(self, conn):
        _post_je(conn, "1121", "121", Decimal("15000000"),
                 date(2026, 5, 17), "CF-INV-SELL")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        assert cf.total_investing == Decimal("15000000")


class TestCashFlowFinancing:
    def test_capital_contribution_is_financing_inflow(self, conn):
        _post_je(conn, "1121", "411", Decimal("100000000"),
                 date(2026, 5, 20), "CF-FIN-CAPITAL")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        assert cf.total_financing == Decimal("100000000")
        codes = {l.code for l in cf.financing}
        assert "411" in codes

    def test_long_term_loan_is_financing_inflow(self, conn):
        _post_je(conn, "1121", "341", Decimal("80000000"),
                 date(2026, 5, 21), "CF-FIN-LOAN-IN")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        assert cf.total_financing == Decimal("80000000")

    def test_loan_repayment_is_financing_outflow(self, conn):
        _post_je(conn, "311", "1121", Decimal("30000000"),
                 date(2026, 5, 22), "CF-FIN-REPAY")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        assert cf.total_financing == Decimal("-30000000")


class TestCashFlowNet:
    def test_net_cash_flow_equals_sum_of_three_sections(self, conn):
        _post_je(conn, "1121", "511", Decimal("10000000"),  # +OP
                 date(2026, 5, 10), "CF-NET-OP")
        _post_je(conn, "2111", "1121", Decimal("5000000"),  # -INV
                 date(2026, 5, 11), "CF-NET-INV")
        _post_je(conn, "1121", "341", Decimal("20000000"),  # +FIN
                 date(2026, 5, 12), "CF-NET-FIN")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        assert cf.total_operating == Decimal("10000000")
        assert cf.total_investing == Decimal("-5000000")
        assert cf.total_financing == Decimal("20000000")
        assert cf.net_cash_flow == Decimal("25000000")

    def test_zero_period_returns_empty_sections_and_zero(self, conn):
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        # No journal entries in fresh test DB for this currency in this period
        assert cf.total_operating == Decimal("0")
        assert cf.total_investing == Decimal("0")
        assert cf.total_financing == Decimal("0")
        assert cf.net_cash_flow == Decimal("0")

    def test_period_filter_excludes_out_of_range_entries(self, conn):
        _post_je(conn, "1121", "511", Decimal("5000000"),
                 date(2026, 5, 10), "CF-FILT-IN")
        _post_je(conn, "1121", "511", Decimal("9999999"),
                 date(2026, 6, 5), "CF-FILT-OUT")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        assert cf.total_operating == Decimal("5000000")


class TestCashFlowSectionClassification:
    def test_account_with_explicit_section_overrides_default(self, conn):
        """cash_flow_section trên bảng accounts được dùng nếu set."""
        conn.execute("UPDATE accounts SET cash_flow_section = 'INVESTING' WHERE code = '1388'")
        _post_je(conn, "1388", "1121", Decimal("4000000"),
                 date(2026, 5, 15), "CF-OVR-1388")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        assert cf.total_investing == Decimal("-4000000")

    def test_section_none_excludes_from_cash_flow(self, conn):
        """Section NONE (eg unrealized FX) không vào cash flow."""
        # 831 - Unrealized FX → NONE; DR 831 / CR 1121 không nên hiện
        _post_je(conn, "831", "1121", Decimal("1000000"),
                 date(2026, 5, 15), "CF-NONE-831")
        cf = get_cash_flow_statement(conn, date(2026, 5, 1), date(2026, 5, 31), "VND")
        # 831 marked NONE → exclude from all sections
        assert cf.total_operating == Decimal("0")
        assert cf.total_investing == Decimal("0")
        assert cf.total_financing == Decimal("0")
