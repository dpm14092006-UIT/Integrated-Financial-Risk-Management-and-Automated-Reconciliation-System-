"""Statistical Key Figures (SKF) tests — phân bổ chi phí theo SKF.

Theo curriculum SAP CO:
- SKF master: unit_of_measure (PERSON, SQM, MINUTE...), category (FIXED, TOTAL)
- SKF values: gán giá trị cho từng cost center + period
- SKF allocation: phân bổ chi phí từ sender → receivers theo tỷ lệ SKF
"""
from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services.controlling_service import (
    allocate_by_skf,
    create_skf,
    get_skf_values,
    list_skfs,
    post_skf_value,
)


class TestSKFMaster:
    def test_seeded_skfs_exist(self, conn):
        skfs = list_skfs(conn)
        codes = {s["code"] for s in skfs}
        assert "SKF_HEADCOUNT" in codes
        assert "SKF_AREA" in codes

    def test_filter_fixed_category(self, conn):
        skfs = list_skfs(conn, category="FIXED")
        assert all(s["category"] == "FIXED" for s in skfs)
        codes = {s["code"] for s in skfs}
        assert "SKF_HEADCOUNT" in codes  # FIXED

    def test_filter_total_category(self, conn):
        skfs = list_skfs(conn, category="TOTAL")
        codes = {s["code"] for s in skfs}
        assert "SKF_TXN_VOL" in codes

    def test_create_new_skf(self, conn):
        code = f"SKF_TEST_{uuid4().hex[:6]}"
        skf = create_skf(
            conn, code=code, name="Test SKF",
            unit_of_measure="WIDGETS", category="TOTAL",
            created_by="finance@psp.vn",
        )
        assert skf["code"] == code
        assert skf["category"] == "TOTAL"

    def test_invalid_category_raises_422(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            create_skf(
                conn, code=f"SKF_X_{uuid4().hex[:6]}", name="Bad",
                unit_of_measure="X", category="INVALID",
                created_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 422

    def test_duplicate_skf_code_raises_409(self, conn):
        code = f"SKF_DUP_{uuid4().hex[:6]}"
        create_skf(
            conn, code=code, name="First",
            unit_of_measure="P", category="FIXED",
            created_by="finance@psp.vn",
        )
        with pytest.raises(HTTPException) as exc_info:
            create_skf(
                conn, code=code, name="Second",
                unit_of_measure="P", category="FIXED",
                created_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 409


class TestSKFValues:
    def test_seeded_values_for_2026_05(self, conn):
        values = get_skf_values(conn, period_name="2026-05")
        assert len(values) >= 8  # 4 CCs × 2 SKFs

    def test_filter_by_skf_code(self, conn):
        values = get_skf_values(conn, skf_code="SKF_HEADCOUNT", period_name="2026-05")
        ccs = {v["cost_center_code"] for v in values}
        assert {"FIN", "RISK", "TECH", "OPS"}.issubset(ccs)

    def test_post_new_value(self, conn):
        result = post_skf_value(
            conn, skf_code="SKF_HEADCOUNT", cost_center_code="FIN",
            period_name="2026-07", value=Decimal("20"),
            posted_by="finance@psp.vn",
        )
        assert result["value"] == Decimal("20")

    def test_repost_overwrites_value(self, conn):
        post_skf_value(
            conn, skf_code="SKF_AREA", cost_center_code="FIN",
            period_name="2026-08", value=Decimal("100"),
            posted_by="finance@psp.vn",
        )
        post_skf_value(
            conn, skf_code="SKF_AREA", cost_center_code="FIN",
            period_name="2026-08", value=Decimal("250"),
            posted_by="finance@psp.vn",
        )
        values = get_skf_values(conn, skf_code="SKF_AREA", cost_center_code="FIN", period_name="2026-08")
        assert len(values) == 1
        assert values[0]["value"] == Decimal("250")

    def test_negative_value_rejected(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            post_skf_value(
                conn, skf_code="SKF_HEADCOUNT", cost_center_code="FIN",
                period_name="2026-09", value=Decimal("-1"),
                posted_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 422

    def test_unknown_skf_raises_404(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            post_skf_value(
                conn, skf_code="NONEXISTENT", cost_center_code="FIN",
                period_name="2026-05", value=Decimal("1"),
                posted_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 404

    def test_unknown_cost_center_raises_404(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            post_skf_value(
                conn, skf_code="SKF_HEADCOUNT", cost_center_code="UNKNOWN_CC",
                period_name="2026-05", value=Decimal("10"),
                posted_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 404


class TestSKFAllocation:
    def test_proportional_by_headcount(self, conn):
        # Seeded: FIN=15, RISK=10, TECH=25 → total=50
        # Allocate 1,000,000 VND → FIN gets 300k, RISK gets 200k, TECH gets 500k
        results = allocate_by_skf(
            conn, sender_cost_center="OPS",
            receiver_cost_centers=["FIN", "RISK", "TECH"],
            skf_code="SKF_HEADCOUNT", period_name="2026-05",
            total_amount=Decimal("1000000"), posted_by="finance@psp.vn",
        )
        by_cc = {r["cost_center_code"]: r["allocated_amount"] for r in results}
        assert by_cc["FIN"] == Decimal("300000.00")
        assert by_cc["RISK"] == Decimal("200000.00")
        # TECH gets remainder (last one), absorbs rounding drift
        assert by_cc["TECH"] == Decimal("500000.00")
        # Total preserved
        total = sum(r["allocated_amount"] for r in results)
        assert total == Decimal("1000000")

    def test_proportional_by_area(self, conn):
        # Seeded: FIN=200, RISK=150 → total=350
        results = allocate_by_skf(
            conn, sender_cost_center="OPS",
            receiver_cost_centers=["FIN", "RISK"],
            skf_code="SKF_AREA", period_name="2026-05",
            total_amount=Decimal("700000"), posted_by="finance@psp.vn",
        )
        by_cc = {r["cost_center_code"]: r["allocated_amount"] for r in results}
        # FIN: 700000 * 200/350 = 400000
        # RISK: 700000 - 400000 = 300000 (gets remainder)
        assert by_cc["FIN"] == Decimal("400000.00")
        assert by_cc["RISK"] == Decimal("300000.00")

    def test_missing_skf_value_raises_404(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            allocate_by_skf(
                conn, sender_cost_center="OPS",
                receiver_cost_centers=["FIN", "RISK"],
                skf_code="SKF_HEADCOUNT", period_name="2026-12",  # no values
                total_amount=Decimal("1000"), posted_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 404

    def test_zero_total_skf_raises_422(self, conn):
        # Post 0 for both CCs
        post_skf_value(conn, skf_code="SKF_HEADCOUNT", cost_center_code="FIN",
                        period_name="2026-11", value=Decimal("0"),
                        posted_by="finance@psp.vn")
        post_skf_value(conn, skf_code="SKF_HEADCOUNT", cost_center_code="RISK",
                        period_name="2026-11", value=Decimal("0"),
                        posted_by="finance@psp.vn")
        with pytest.raises(HTTPException) as exc_info:
            allocate_by_skf(
                conn, sender_cost_center="OPS",
                receiver_cost_centers=["FIN", "RISK"],
                skf_code="SKF_HEADCOUNT", period_name="2026-11",
                total_amount=Decimal("1000"), posted_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 422

    def test_negative_amount_raises_422(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            allocate_by_skf(
                conn, sender_cost_center="OPS",
                receiver_cost_centers=["FIN", "RISK"],
                skf_code="SKF_HEADCOUNT", period_name="2026-05",
                total_amount=Decimal("-1"), posted_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 422

    def test_no_receivers_raises_422(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            allocate_by_skf(
                conn, sender_cost_center="OPS", receiver_cost_centers=[],
                skf_code="SKF_HEADCOUNT", period_name="2026-05",
                total_amount=Decimal("1000"), posted_by="finance@psp.vn",
            )
        assert exc_info.value.status_code == 422
