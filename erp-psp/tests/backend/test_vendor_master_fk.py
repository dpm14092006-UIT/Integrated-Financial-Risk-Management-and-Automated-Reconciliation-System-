"""Vendor master FK validation tests.

Trước đây bills.vendor_id là VARCHAR tự do — không validate.
Sau khi thêm FK check trong ap_service.create_bill:
- Tạo bill với vendor không tồn tại → 404
- Tạo bill với vendor bị inactive → 409
- Tạo bill với vendor hợp lệ → success
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.schemas.finance import BillCreate
from app.services.ap_service import create_bill


def _make_bill(vendor_id: str, **kw) -> BillCreate:
    return BillCreate(
        vendor_id=vendor_id,
        vendor_name=kw.get("vendor_name", "Test Vendor"),
        amount=kw.get("amount", Decimal("1000000")),
        currency=kw.get("currency", "VND"),
        due_date=kw.get("due_date", date(2026, 6, 30)),
        bill_ref=kw.get("bill_ref", f"BILL-{uuid4().hex[:8]}"),
        category=kw.get("category", "ACQUIRING_FEE"),
    )


class TestVendorFKValidation:
    def test_existing_vendor_allows_bill_creation(self, conn):
        bill = create_bill(conn, _make_bill("VND001"))
        assert bill.vendor_id == "VND001"

    def test_nonexistent_vendor_raises_404(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            create_bill(conn, _make_bill("NONEXISTENT_VENDOR_XYZ"))
        assert exc_info.value.status_code == 404
        assert "không tồn tại" in exc_info.value.detail

    def test_inactive_vendor_raises_409(self, conn):
        # Deactivate VEN001
        conn.execute("UPDATE vendor_master SET is_active = FALSE WHERE vendor_id = 'VEN001'")
        with pytest.raises(HTTPException) as exc_info:
            create_bill(conn, _make_bill("VEN001"))
        assert exc_info.value.status_code == 409
        assert "vô hiệu hóa" in exc_info.value.detail

    def test_multiple_bills_for_same_vendor_succeed(self, conn):
        b1 = create_bill(conn, _make_bill("AWS_INFRA"))
        b2 = create_bill(conn, _make_bill("AWS_INFRA"))
        assert b1.id != b2.id
        assert b1.vendor_id == b2.vendor_id == "AWS_INFRA"


class TestSeededVendorMasterIntegrity:
    def test_all_individual_vendors_seeded(self, conn):
        for vendor_id in ["VND001", "VEN001", "VCB_FEES", "VISA_NETWORK",
                           "MASTERCARD_NETWORK", "AWS_INFRA"]:
            row = conn.execute(
                "SELECT is_active FROM vendor_master WHERE vendor_id = ?",
                [vendor_id],
            ).fetchone()
            assert row is not None, f"Missing vendor {vendor_id}"
            assert row[0] is True, f"Vendor {vendor_id} should be active"

    def test_vendor_master_count_at_least_10(self, conn):
        count = conn.execute("SELECT COUNT(*) FROM vendor_master").fetchone()[0]
        assert count >= 10, f"Expected at least 10 vendors, got {count}"


class TestVendorFKAuditTrail:
    def test_bill_creation_logs_vendor_in_audit(self, conn):
        bill = create_bill(conn, _make_bill("VCB_FEES"))
        rows = conn.execute(
            """
            SELECT reason FROM audit_trail
            WHERE entity_type = 'bill' AND entity_id = ?
            """,
            [str(bill.id)],
        ).fetchall()
        assert any("VCB_FEES" in r[0] for r in rows if r[0])

    def test_failed_vendor_validation_does_not_create_bill(self, conn):
        before = conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0]
        with pytest.raises(HTTPException):
            create_bill(conn, _make_bill("PHANTOM_VENDOR"))
        after = conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0]
        assert before == after, "No bill should be created if vendor validation fails"
