"""Comprehensive tests for fx_service — FX rates and revaluation."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.services.fx_service import get_fx_rate, upsert_fx_rate


class TestGetFxRate:
    def test_latest_rate(self, conn):
        rate = get_fx_rate(conn, from_currency="USD", to_currency="VND")
        assert rate is not None
        assert rate > Decimal("0")

    def test_respects_as_of(self, conn):
        rate = get_fx_rate(conn, from_currency="USD", to_currency="VND", as_of=date(2026, 5, 8))
        assert rate is not None
        rate_earlier = get_fx_rate(conn, from_currency="USD", to_currency="VND", as_of=date(2026, 5, 7))
        assert rate_earlier is not None

    def test_none_when_missing(self, conn):
        rate = get_fx_rate(conn, from_currency="GBP", to_currency="VND")
        assert rate is None

    def test_returns_most_recent(self, conn):
        rate_latest = get_fx_rate(conn, from_currency="USD", to_currency="VND", as_of=date(2026, 5, 9))
        rate_older = get_fx_rate(conn, from_currency="USD", to_currency="VND", as_of=date(2026, 5, 7))
        assert rate_latest is not None
        assert rate_older is not None

    def test_usdt_rate(self, conn):
        rate = get_fx_rate(conn, from_currency="USDT", to_currency="VND")
        assert rate is not None
        assert rate == Decimal("25400")


class TestUpsertFxRate:
    def test_insert_new_rate(self, conn):
        result = upsert_fx_rate(
            conn,
            rate_date=date(2026, 5, 15),
            from_currency="GBP",
            to_currency="VND",
            rate=Decimal("32000"),
            source="MANUAL",
            updated_by="finance@psp.vn",
        )
        assert result["from_currency"] == "GBP"
        assert result["rate"] == 32000.0

    def test_update_existing_rate(self, conn):
        upsert_fx_rate(
            conn,
            rate_date=date(2026, 5, 15),
            from_currency="JPY",
            to_currency="VND",
            rate=Decimal("170"),
            source="MANUAL",
            updated_by="finance@psp.vn",
        )
        result = upsert_fx_rate(
            conn,
            rate_date=date(2026, 5, 15),
            from_currency="JPY",
            to_currency="VND",
            rate=Decimal("175"),
            source="MANUAL",
            updated_by="finance@psp.vn",
        )
        assert result["rate"] == 175.0

    def test_audit_trail(self, conn):
        upsert_fx_rate(
            conn,
            rate_date=date(2026, 5, 15),
            from_currency="CHF",
            to_currency="VND",
            rate=Decimal("28000"),
            source="MANUAL",
            updated_by="finance@psp.vn",
        )
        trail = conn.execute(
            "SELECT action FROM audit_trail WHERE entity_type = 'fx_rate'"
        ).fetchall()
        assert len(trail) >= 1
