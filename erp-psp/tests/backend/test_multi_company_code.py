"""Multi-Company Code support tests.

Theo curriculum SAP FI:
- Mỗi Company Code = đơn vị pháp lý độc lập, có set sổ sách riêng
- 1 Client có thể chứa nhiều Company Codes (PSP_VN, PSP_SG, PSP_TH)
- Trial Balance, Balance Sheet, P&L có thể filter theo từng CC
- Consolidated reports (B01-DN-HN) tổng hợp toàn bộ CCs
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from app.schemas.ledger import JournalEntryCreate, JournalLineCreate
from app.services.ledger_service import (
    approve_journal,
    create_draft,
    get_trial_balance,
)

from .conftest import get_account_id


def _post_je(
    conn,
    dr_code: str,
    cr_code: str,
    amount: Decimal,
    *,
    company_code: str = "PSP_VN",
    entry_date: date = date(2026, 5, 15),
    reference: str | None = None,
    created_by: str = "finance@psp.vn",
    approved_by: str = "chief@psp.vn",
):
    """Post a balanced JE under a specific company code."""
    reference = reference or f"MCC-{uuid4().hex[:8]}"
    entry = JournalEntryCreate(
        entry_date=entry_date,
        reference=reference,
        description=f"MCC test {reference}",
        created_by=created_by,
        company_code=company_code,
        lines=[
            JournalLineCreate(
                account_id=get_account_id(conn, dr_code),
                debit=amount, credit=Decimal("0"),
                currency="VND", exchange_rate=Decimal("1"),
            ),
            JournalLineCreate(
                account_id=get_account_id(conn, cr_code),
                debit=Decimal("0"), credit=amount,
                currency="VND", exchange_rate=Decimal("1"),
            ),
        ],
    )
    draft = create_draft(conn, entry, created_by=created_by)
    return approve_journal(conn, draft.id, approved_by=approved_by)


class TestSeededCompanyCodes:
    def test_three_company_codes_seeded(self, conn):
        rows = conn.execute(
            "SELECT code, currency FROM company_codes WHERE is_active = TRUE ORDER BY code"
        ).fetchall()
        codes = {r[0] for r in rows}
        assert "PSP_VN" in codes
        assert "PSP_SG" in codes
        assert "PSP_TH" in codes

    def test_each_company_has_own_currency(self, conn):
        rows = conn.execute(
            "SELECT code, currency FROM company_codes"
        ).fetchall()
        cc_to_curr = {r[0]: r[1] for r in rows}
        assert cc_to_curr.get("PSP_VN") == "VND"
        assert cc_to_curr.get("PSP_SG") == "SGD"
        assert cc_to_curr.get("PSP_TH") == "THB"


class TestPerCompanyCodeTrialBalance:
    def test_trial_balance_filter_by_company_code(self, conn):
        # Post JEs under different CCs
        _post_je(conn, "1121", "511", Decimal("10000000"), company_code="PSP_VN")
        _post_je(conn, "1121", "511", Decimal("5000000"),  company_code="PSP_SG")

        tb_vn = get_trial_balance(conn, as_of=date(2026, 5, 31), company_code="PSP_VN")
        tb_sg = get_trial_balance(conn, as_of=date(2026, 5, 31), company_code="PSP_SG")

        # PSP_VN has 10M, PSP_SG has 5M — separate
        rev_vn = next((r for r in tb_vn.rows if r.code == "511"), None)
        rev_sg = next((r for r in tb_sg.rows if r.code == "511"), None)
        assert rev_vn is not None and abs(rev_vn.total_credit - Decimal("10000000")) < 0.01
        assert rev_sg is not None and abs(rev_sg.total_credit - Decimal("5000000")) < 0.01

    def test_trial_balance_balanced_per_company_code(self, conn):
        _post_je(conn, "1121", "511", Decimal("3000000"), company_code="PSP_VN")
        _post_je(conn, "1121", "511", Decimal("7000000"), company_code="PSP_SG")
        for cc in ["PSP_VN", "PSP_SG"]:
            tb = get_trial_balance(conn, as_of=date(2026, 5, 31), company_code=cc)
            assert tb.is_balanced, f"TB for {cc} not balanced"


class TestConsolidatedTrialBalance:
    def test_consolidated_sums_all_company_codes(self, conn):
        _post_je(conn, "1121", "511", Decimal("1000000"), company_code="PSP_VN")
        _post_je(conn, "1121", "511", Decimal("2000000"), company_code="PSP_SG")
        _post_je(conn, "1121", "511", Decimal("3000000"), company_code="PSP_TH")
        tb_all = get_trial_balance(conn, as_of=date(2026, 5, 31), company_code="ALL")
        rev = next((r for r in tb_all.rows if r.code == "511"), None)
        # Consolidated should be 1M + 2M + 3M = 6M
        assert rev is not None
        assert abs(rev.total_credit - Decimal("6000000")) < 0.01

    def test_no_filter_means_consolidated(self, conn):
        _post_je(conn, "1121", "511", Decimal("4000000"), company_code="PSP_VN")
        _post_je(conn, "1121", "511", Decimal("6000000"), company_code="PSP_SG")
        # No company_code → default is consolidated
        tb_no_filter = get_trial_balance(conn, as_of=date(2026, 5, 31))
        rev = next((r for r in tb_no_filter.rows if r.code == "511"), None)
        assert rev is not None
        assert abs(rev.total_credit - Decimal("10000000")) < 0.01

    def test_consolidated_balanced(self, conn):
        _post_je(conn, "1121", "511", Decimal("1000000"), company_code="PSP_VN")
        _post_je(conn, "1121", "511", Decimal("2000000"), company_code="PSP_SG")
        tb_all = get_trial_balance(conn, as_of=date(2026, 5, 31), company_code="ALL")
        assert tb_all.is_balanced


class TestCompanyCodeIsolation:
    def test_unique_company_code_filter(self, conn):
        _post_je(conn, "1121", "511", Decimal("100"), company_code="PSP_VN")
        _post_je(conn, "1121", "511", Decimal("999"), company_code="PSP_SG")

        # PSP_VN should not see the PSP_SG entry
        tb_vn = get_trial_balance(conn, as_of=date(2026, 5, 31), company_code="PSP_VN")
        rev_vn = next((r for r in tb_vn.rows if r.code == "511"), None)
        # Only the 100 from PSP_VN, not 999 from PSP_SG
        assert rev_vn is not None
        assert abs(rev_vn.total_credit - Decimal("100")) < 0.01

    def test_nonexistent_cc_returns_empty(self, conn):
        _post_je(conn, "1121", "511", Decimal("100"), company_code="PSP_VN")
        tb = get_trial_balance(conn, as_of=date(2026, 5, 31), company_code="PSP_NOWHERE")
        # No entries match → all rows have 0 balance
        rev = next((r for r in tb.rows if r.code == "511"), None)
        assert rev is not None
        assert rev.total_credit == Decimal("0")
