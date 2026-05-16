"""Controlling Area + Operating Concern tests.

Theo curriculum SAP CO:
- Operating Concern: thị trường có cấu trúc đồng nhất (CO-PA)
- Controlling Area: đơn vị self-contained quản lý revenue/expense; 1 CA chứa nhiều CC
- Cost Center/Profit Center/Internal Order phải thuộc 1 Controlling Area
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.services.controlling_service import (
    get_controlling_area,
    list_controlling_areas,
    list_operating_concerns,
)


class TestOperatingConcerns:
    def test_seeded_operating_concern_exists(self, conn):
        ocs = list_operating_concerns(conn)
        codes = {oc["code"] for oc in ocs}
        assert "OC_PSP_GLOBAL" in codes

    def test_active_only_filter(self, conn):
        ocs_active = list_operating_concerns(conn, active_only=True)
        ocs_all = list_operating_concerns(conn, active_only=False)
        assert len(ocs_active) <= len(ocs_all)


class TestControllingAreas:
    def test_seeded_ca_exists(self, conn):
        cas = list_controlling_areas(conn)
        codes = {ca["code"] for ca in cas}
        assert "CA_PSP" in codes

    def test_ca_links_to_operating_concern(self, conn):
        ca = get_controlling_area(conn, "CA_PSP")
        assert ca["operating_concern"] == "OC_PSP_GLOBAL"

    def test_ca_has_currency_and_fiscal_variant(self, conn):
        ca = get_controlling_area(conn, "CA_PSP")
        assert ca["currency"] == "VND"
        assert ca["fiscal_year_variant"] == "K4"

    def test_nonexistent_ca_raises_404(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            get_controlling_area(conn, "NONEXISTENT_CA")
        assert exc_info.value.status_code == 404

    def test_filter_by_operating_concern(self, conn):
        cas = list_controlling_areas(conn, operating_concern="OC_PSP_GLOBAL")
        assert all(ca["operating_concern"] == "OC_PSP_GLOBAL" for ca in cas)
        codes = {ca["code"] for ca in cas}
        assert "CA_PSP" in codes


class TestControllingAreaAssignments:
    def test_company_code_assigned_to_ca(self, conn):
        row = conn.execute(
            "SELECT controlling_area FROM company_codes WHERE code = 'PSP_VN'"
        ).fetchone()
        assert row is not None
        assert row[0] == "CA_PSP"

    def test_all_cost_centers_belong_to_ca(self, conn):
        rows = conn.execute("SELECT controlling_area FROM cost_centers").fetchall()
        assert len(rows) > 0
        for row in rows:
            assert row[0] == "CA_PSP", "All seeded cost centers should belong to CA_PSP"

    def test_all_profit_centers_belong_to_ca(self, conn):
        rows = conn.execute("SELECT controlling_area FROM profit_centers").fetchall()
        assert len(rows) > 0
        for row in rows:
            assert row[0] == "CA_PSP"

    def test_all_internal_orders_belong_to_ca(self, conn):
        rows = conn.execute("SELECT controlling_area FROM internal_orders").fetchall()
        assert len(rows) > 0
        for row in rows:
            assert row[0] == "CA_PSP"

    def test_cost_elements_belong_to_ca(self, conn):
        rows = conn.execute(
            "SELECT controlling_area FROM cost_elements WHERE is_active = TRUE"
        ).fetchall()
        assert len(rows) > 0
        for row in rows:
            assert row[0] == "CA_PSP"

    def test_skfs_belong_to_ca(self, conn):
        rows = conn.execute(
            "SELECT controlling_area FROM statistical_key_figures WHERE is_active = TRUE"
        ).fetchall()
        assert len(rows) > 0
        for row in rows:
            assert row[0] == "CA_PSP"
