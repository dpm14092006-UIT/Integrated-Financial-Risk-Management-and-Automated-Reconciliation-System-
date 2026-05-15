"""Comprehensive tests for risk_service — ML scoring with rule-based fallback."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
import respx
from httpx import Response

from app.core.config import get_settings
from app.core.events import RiskAlertEvent
from app.services.risk_service import (
    _apply_business_risk_overlay,
    _rule_based_score,
    _score_to_risk_level,
    compute_sla_deadline,
    score_transaction,
)

from .conftest import MockPublisher, create_transaction


def _mock_ml_response(
    score: float = 0.15,
    risk_level: str = "LOW",
    anomaly_score: float = 0.1,
    lgbm_score: float = 0.12,
):
    return Response(
        200,
        json=[
            {
                "score": score,
                "risk_level": risk_level,
                "model_version": "v4-test",
                "anomaly_score": anomaly_score,
                "lgbm_score": lgbm_score,
                "catboost_score": 0.11,
                "feature_weights": [
                    {"feature": "amount_log", "weight": 0.3, "value": 17.7, "direction": "neutral"}
                ],
            }
        ],
    )


class TestScoreTransaction:
    @pytest.mark.asyncio
    async def test_ml_success(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RISK-ML-OK")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=_mock_ml_response(0.15, "LOW")
            )
            result = await score_transaction(conn, txn.id, pub, settings=settings)
        assert result.score == 0.15
        assert result.is_fallback is False

    @pytest.mark.asyncio
    async def test_ml_fallback_on_timeout(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RISK-ML-TIMEOUT")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                side_effect=Exception("Connection timeout")
            )
            result = await score_transaction(conn, txn.id, pub, settings=settings)
        assert result.is_fallback is True
        assert result.score > 0

    @pytest.mark.asyncio
    async def test_ml_fallback_on_503(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RISK-ML-503")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(503, json={"error": "Service unavailable"})
            )
            result = await score_transaction(conn, txn.id, pub, settings=settings)
        assert result.is_fallback is True

    @pytest.mark.asyncio
    async def test_publishes_alert_above_06(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RISK-ALERT-HIGH", amount=Decimal("900000000"))
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=_mock_ml_response(0.85, "CRITICAL")
            )
            await score_transaction(conn, txn.id, pub, settings=settings)
        assert len(pub.events) >= 1
        assert isinstance(pub.events[-1], RiskAlertEvent)

    @pytest.mark.asyncio
    async def test_no_alert_below_06(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RISK-NO-ALERT")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=_mock_ml_response(0.15, "LOW")
            )
            await score_transaction(conn, txn.id, pub, settings=settings)
        assert len(pub.events) == 0

    @pytest.mark.asyncio
    async def test_updates_transaction_record(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RISK-UPDATE")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=_mock_ml_response(0.45, "MEDIUM")
            )
            await score_transaction(conn, txn.id, pub, settings=settings)
        row = conn.execute(
            "SELECT risk_score, risk_status FROM transactions WHERE id = ?",
            [str(txn.id)],
        ).fetchone()
        assert row is not None
        assert float(row[0]) == pytest.approx(0.45, abs=0.01)

    @pytest.mark.asyncio
    async def test_creates_risk_score_record(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RISK-RECORD")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=_mock_ml_response(0.20, "LOW")
            )
            await score_transaction(conn, txn.id, pub, settings=settings)
        count = conn.execute(
            "SELECT COUNT(*) FROM risk_scores WHERE transaction_id = ?",
            [str(txn.id)],
        ).fetchone()[0]
        assert count >= 1

    @pytest.mark.asyncio
    async def test_creates_xai_explanation(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RISK-XAI")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=_mock_ml_response(0.20, "LOW")
            )
            await score_transaction(conn, txn.id, pub, settings=settings)
        count = conn.execute("SELECT COUNT(*) FROM xai_explanations").fetchone()[0]
        assert count >= 1


class TestRuleBasedScore:
    def test_pre_screen_blocked(self):
        txn = {"amount": 1000000, "currency": "VND", "channel": "FIAT", "pre_screen_result": "BLOCK"}
        result = _rule_based_score(txn, ["PRE_SCREEN_BLOCKED"])
        assert result["score"] >= 0.95

    def test_pre_screen_review(self):
        txn = {"amount": 1000000, "currency": "VND", "channel": "FIAT", "pre_screen_result": "REVIEW"}
        result = _rule_based_score(txn, [])
        assert result["score"] >= 0.55

    def test_blacklist_codes(self):
        txn = {"amount": 1000000, "currency": "VND", "channel": "FIAT"}
        result = _rule_based_score(txn, ["BLACKLIST_OFAC"])
        assert result["score"] >= 0.95

    def test_velocity_1h(self):
        txn = {"amount": 1000000, "currency": "VND", "channel": "FIAT"}
        result = _rule_based_score(txn, ["VELOCITY_1H_HIGH"])
        assert result["score"] >= 0.60

    def test_high_value_vnd(self):
        txn = {"amount": 5000000000, "currency": "VND", "channel": "FIAT"}
        result = _rule_based_score(txn, [])
        assert result["score"] >= 0.70
        assert "VERY_HIGH_VALUE" in result["reason_codes"]

    def test_crypto_channel(self):
        txn = {"amount": 1000000, "currency": "VND", "channel": "CRYPTO"}
        result = _rule_based_score(txn, [])
        assert result["score"] >= 0.35
        assert "HIGH_RISK_CHANNEL" in result["reason_codes"]

    def test_baseline_no_flags(self):
        txn = {"amount": 100000, "currency": "VND", "channel": "FIAT"}
        result = _rule_based_score(txn, [])
        assert result["score"] == 0.05


class TestBusinessOverlay:
    def test_sanctions_raises_score(self):
        txn = {"amount": 1000000, "currency": "VND", "channel": "FIAT", "raw_payload": "{}"}
        payload = {"score": 0.10, "risk_level": "LOW", "reason_codes": []}
        result = _apply_business_risk_overlay(txn, payload, ["BLACKLIST_OFAC"])
        assert result["score"] >= 0.92

    def test_extreme_value_vnd(self):
        txn = {"amount": 10000000000, "currency": "VND", "channel": "FIAT", "raw_payload": "{}"}
        payload = {"score": 0.10, "risk_level": "LOW", "reason_codes": []}
        result = _apply_business_risk_overlay(txn, payload, [])
        assert result["score"] >= 0.88

    def test_crypto_cross_border(self):
        import json
        txn = {
            "amount": 50000, "currency": "USDT", "channel": "CRYPTO",
            "raw_payload": json.dumps({"is_cross_border": True}),
        }
        payload = {"score": 0.10, "risk_level": "LOW", "reason_codes": []}
        result = _apply_business_risk_overlay(txn, payload, [])
        assert result["score"] >= 0.86

    def test_fan_out_high(self):
        import json
        txn = {
            "amount": 1000000, "currency": "VND", "channel": "FIAT",
            "raw_payload": json.dumps({"fan_out_ratio": 0.80}),
        }
        payload = {"score": 0.10, "risk_level": "LOW", "reason_codes": []}
        result = _apply_business_risk_overlay(txn, payload, [])
        assert result["score"] >= 0.82


class TestScoreToRiskLevel:
    def test_critical(self):
        assert _score_to_risk_level(0.90) == "CRITICAL"

    def test_high(self):
        assert _score_to_risk_level(0.70) == "HIGH"

    def test_medium(self):
        assert _score_to_risk_level(0.45) == "MEDIUM"

    def test_low(self):
        assert _score_to_risk_level(0.20) == "LOW"


class TestSLADeadline:
    def test_critical_1h(self):
        base = datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)
        deadline = compute_sla_deadline("CRITICAL", base)
        assert deadline == datetime(2026, 5, 15, 11, 0, tzinfo=timezone.utc)

    def test_high_4h(self):
        base = datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)
        deadline = compute_sla_deadline("HIGH", base)
        assert deadline == datetime(2026, 5, 15, 14, 0, tzinfo=timezone.utc)

    def test_medium_24h(self):
        base = datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)
        deadline = compute_sla_deadline("MEDIUM", base)
        assert deadline == datetime(2026, 5, 16, 10, 0, tzinfo=timezone.utc)

    def test_low_72h(self):
        base = datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)
        deadline = compute_sla_deadline("LOW", base)
        assert deadline == datetime(2026, 5, 18, 10, 0, tzinfo=timezone.utc)
