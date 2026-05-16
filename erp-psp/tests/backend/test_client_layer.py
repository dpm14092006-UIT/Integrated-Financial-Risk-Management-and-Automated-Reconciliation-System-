"""Client layer (SAP multi-tenancy) tests.

Theo SAP architecture:
- Client = top of organizational hierarchy = independent environment
- 1 Client → many Company Codes
- Typical clients: Production, QAS (testing), DEV/Demo
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.services.controlling_service import (
    get_client,
    list_clients,
    list_company_codes_for_client,
)


class TestClientMaster:
    def test_three_clients_seeded(self, conn):
        clients = list_clients(conn)
        codes = {c["code"] for c in clients}
        assert "CLIENT_PSP" in codes
        assert "CLIENT_DEMO" in codes
        assert "CLIENT_QAS" in codes

    def test_production_flag_set_correctly(self, conn):
        prod = get_client(conn, "CLIENT_PSP")
        demo = get_client(conn, "CLIENT_DEMO")
        qas  = get_client(conn, "CLIENT_QAS")
        assert prod["is_production"] is True
        assert demo["is_production"] is False
        assert qas["is_production"] is False

    def test_nonexistent_client_raises_404(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            get_client(conn, "CLIENT_NONEXISTENT")
        assert exc_info.value.status_code == 404


class TestClientCompanyCodeHierarchy:
    def test_all_company_codes_belong_to_production_client(self, conn):
        ccs = list_company_codes_for_client(conn, "CLIENT_PSP")
        codes = {cc["code"] for cc in ccs}
        # All 3 seeded CCs should be under CLIENT_PSP
        assert "PSP_VN" in codes
        assert "PSP_SG" in codes
        assert "PSP_TH" in codes

    def test_demo_client_has_no_company_codes(self, conn):
        ccs = list_company_codes_for_client(conn, "CLIENT_DEMO")
        # Demo client has no seeded CCs
        assert len(ccs) == 0

    def test_company_code_has_correct_client_assignment(self, conn):
        row = conn.execute(
            "SELECT client_code FROM company_codes WHERE code = 'PSP_VN'"
        ).fetchone()
        assert row[0] == "CLIENT_PSP"

    def test_can_assign_cc_to_different_client(self, conn):
        """Move PSP_TH to CLIENT_QAS for testing."""
        conn.execute(
            "UPDATE company_codes SET client_code = 'CLIENT_QAS' WHERE code = 'PSP_TH'"
        )
        qas_ccs = list_company_codes_for_client(conn, "CLIENT_QAS")
        psp_ccs = list_company_codes_for_client(conn, "CLIENT_PSP")
        qas_codes = {cc["code"] for cc in qas_ccs}
        psp_codes = {cc["code"] for cc in psp_ccs}
        assert "PSP_TH" in qas_codes
        assert "PSP_TH" not in psp_codes
