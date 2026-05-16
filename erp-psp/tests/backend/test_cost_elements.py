"""Cost Element master tests — Primary (linked to GL) vs Secondary (CO only).

Theo curriculum SAP CO:
- PRIMARY cost element: 1-1 mapping với GL expense/revenue account
  + Category 01 = primary cost, 11 = revenue
- SECONDARY cost element: chỉ tồn tại trong CO, không có GL account
  + Category 42 = assessment, 43 = distribution
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services.controlling_service import (
    create_cost_element,
    deactivate_cost_element,
    get_cost_element,
    list_cost_elements,
)


class TestListCostElements:
    def test_seeded_data_includes_primary_and_secondary(self, conn):
        elements = list_cost_elements(conn)
        types = {e["cost_element_type"] for e in elements}
        assert "PRIMARY" in types
        assert "SECONDARY" in types

    def test_filter_by_type_primary(self, conn):
        elements = list_cost_elements(conn, cost_element_type="PRIMARY")
        assert len(elements) > 0
        for e in elements:
            assert e["cost_element_type"] == "PRIMARY"
            assert e["gl_account_code"] is not None  # Primary must have GL

    def test_filter_by_type_secondary(self, conn):
        elements = list_cost_elements(conn, cost_element_type="SECONDARY")
        assert len(elements) > 0
        for e in elements:
            assert e["cost_element_type"] == "SECONDARY"
            assert e["gl_account_code"] is None  # Secondary must not have GL

    def test_filter_by_category_revenue(self, conn):
        elements = list_cost_elements(conn, category="11")
        for e in elements:
            assert e["category"] == "11"
            assert e["cost_element_type"] == "PRIMARY"

    def test_inactive_excluded_by_default(self, conn):
        conn.execute("UPDATE cost_elements SET is_active = FALSE WHERE code = 'CE_641'")
        elements = list_cost_elements(conn)
        codes = {e["code"] for e in elements}
        assert "CE_641" not in codes


class TestGetCostElement:
    def test_returns_existing_primary(self, conn):
        ce = get_cost_element(conn, "CE_611")
        assert ce["cost_element_type"] == "PRIMARY"
        assert ce["gl_account_code"] == "611"

    def test_not_found_raises_404(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            get_cost_element(conn, "NONEXISTENT")
        assert exc_info.value.status_code == 404


class TestCreatePrimaryCostElement:
    def test_create_with_valid_gl_account(self, conn):
        ce = create_cost_element(
            conn,
            code=f"CE_TEST_{uuid4().hex[:6]}",
            name="Test Primary CE",
            cost_element_type="PRIMARY",
            category="01",
            gl_account_code="611",
            created_by="finance@psp.vn",
        )
        assert ce["cost_element_type"] == "PRIMARY"
        assert ce["gl_account_code"] == "611"

    def test_primary_without_gl_fails(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            create_cost_element(
                conn, code=f"CE_X_{uuid4().hex[:6]}", name="Bad",
                cost_element_type="PRIMARY", category="01",
                gl_account_code=None, created_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 422

    def test_primary_with_nonexistent_gl_fails(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            create_cost_element(
                conn, code=f"CE_Y_{uuid4().hex[:6]}", name="Bad",
                cost_element_type="PRIMARY", category="01",
                gl_account_code="999999", created_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 404

    def test_primary_with_asset_account_fails(self, conn):
        """PRIMARY CE chỉ link với EXPENSE hoặc REVENUE, không phải ASSET."""
        with pytest.raises(HTTPException) as exc_info:
            create_cost_element(
                conn, code=f"CE_Z_{uuid4().hex[:6]}", name="Bad",
                cost_element_type="PRIMARY", category="01",
                gl_account_code="1121",  # bank account = ASSET
                created_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 422

    def test_primary_with_wrong_category_fails(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            create_cost_element(
                conn, code=f"CE_W_{uuid4().hex[:6]}", name="Bad",
                cost_element_type="PRIMARY", category="42",  # 42 is for secondary
                gl_account_code="611", created_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 422


class TestCreateSecondaryCostElement:
    def test_create_assessment_type(self, conn):
        ce = create_cost_element(
            conn,
            code=f"SCE_AS_{uuid4().hex[:6]}",
            name="Test Assessment",
            cost_element_type="SECONDARY",
            category="42",
            gl_account_code=None,
            created_by="finance@psp.vn",
        )
        assert ce["cost_element_type"] == "SECONDARY"
        assert ce["category"] == "42"
        assert ce["gl_account_code"] is None

    def test_create_distribution_type(self, conn):
        ce = create_cost_element(
            conn,
            code=f"SCE_DIST_{uuid4().hex[:6]}",
            name="Test Distribution",
            cost_element_type="SECONDARY",
            category="43",
            gl_account_code=None,
            created_by="finance@psp.vn",
        )
        assert ce["category"] == "43"

    def test_secondary_with_gl_account_fails(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            create_cost_element(
                conn, code=f"SCE_BAD_{uuid4().hex[:6]}", name="Bad",
                cost_element_type="SECONDARY", category="42",
                gl_account_code="611",  # Secondary must NOT have GL
                created_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 422

    def test_secondary_with_primary_category_fails(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            create_cost_element(
                conn, code=f"SCE_BC_{uuid4().hex[:6]}", name="Bad",
                cost_element_type="SECONDARY", category="01",  # 01 is for primary
                gl_account_code=None, created_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 422


class TestDuplicateAndDeactivate:
    def test_create_duplicate_code_fails(self, conn):
        code = f"CE_DUP_{uuid4().hex[:6]}"
        create_cost_element(
            conn, code=code, name="First",
            cost_element_type="PRIMARY", category="01",
            gl_account_code="611", created_by="finance@psp.vn",
        )
        with pytest.raises(HTTPException) as exc_info:
            create_cost_element(
                conn, code=code, name="Second",
                cost_element_type="PRIMARY", category="01",
                gl_account_code="612", created_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 409

    def test_deactivate_unused_ce_succeeds(self, conn):
        code = f"CE_DEACT_{uuid4().hex[:6]}"
        create_cost_element(
            conn, code=code, name="Will deactivate",
            cost_element_type="PRIMARY", category="01",
            gl_account_code="611", created_by="finance@psp.vn",
        )
        result = deactivate_cost_element(
            conn, code, deactivated_by="finance@psp.vn",
            reason="No longer used",
        )
        assert result["is_active"] is False


class TestSeededCostElementsIntegrity:
    def test_every_primary_ce_links_to_existing_expense_or_revenue_account(self, conn):
        primaries = list_cost_elements(conn, cost_element_type="PRIMARY")
        for ce in primaries:
            gl = ce["gl_account_code"]
            row = conn.execute(
                "SELECT account_type FROM accounts WHERE code = ?", [gl]
            ).fetchone()
            assert row is not None, f"PRIMARY CE {ce['code']} → missing GL {gl}"
            assert row[0] in ("EXPENSE", "REVENUE"), \
                f"PRIMARY CE {ce['code']} → GL {gl} is {row[0]}, must be EXPENSE/REVENUE"

    def test_every_secondary_ce_has_no_gl(self, conn):
        secondaries = list_cost_elements(conn, cost_element_type="SECONDARY")
        for ce in secondaries:
            assert ce["gl_account_code"] is None, \
                f"SECONDARY CE {ce['code']} should not have GL but has {ce['gl_account_code']}"
