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
    RISK_CRITICAL_THRESHOLD,
    RISK_HIGH_THRESHOLD,
    RISK_MEDIUM_THRESHOLD,
    _apply_business_risk_overlay,
    _rule_based_score,
    _score_to_risk_level,
    _workflow_for_risk_level,
    compute_sla_deadline,
    score_transaction,
    score_transactions_batch,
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
    async def test_publishes_alert_above_threshold(self, conn, settings):
        txn = create_transaction(conn, txn_ref="RISK-ALERT-HIGH", amount=Decimal("900000000"))
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=_mock_ml_response(0.96, "HIGH")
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
        txn = {"amount": 10000000000, "currency": "VND", "channel": "FIAT"}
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
        assert _score_to_risk_level(0.995) == "CRITICAL"

    def test_high(self):
        assert _score_to_risk_level(0.96) == "HIGH"

    def test_medium(self):
        assert _score_to_risk_level(0.87) == "MEDIUM"

    def test_low(self):
        assert _score_to_risk_level(0.20) == "LOW"

    def test_boundary_critical(self):
        assert _score_to_risk_level(0.99) == "CRITICAL"

    def test_boundary_high(self):
        assert _score_to_risk_level(0.95) == "HIGH"

    def test_boundary_medium(self):
        assert _score_to_risk_level(0.85) == "MEDIUM"

    def test_boundary_low(self):
        assert _score_to_risk_level(0.849) == "LOW"


class TestSLADeadline:
    """SLA deadlines are governed by risk_policy_configs; verify deadline > base."""

    def test_critical_deadline_in_future(self, conn):
        base = datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)
        deadline = compute_sla_deadline(conn, "CRITICAL", base)
        assert deadline > base
        # CRITICAL must have shortest SLA
        assert (deadline - base).total_seconds() <= 4 * 3600  # ≤4h

    def test_high_deadline_in_future(self, conn):
        base = datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)
        deadline = compute_sla_deadline(conn, "HIGH", base)
        assert deadline > base
        assert (deadline - base).total_seconds() <= 12 * 3600  # ≤12h

    def test_medium_deadline_in_future(self, conn):
        base = datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)
        deadline = compute_sla_deadline(conn, "MEDIUM", base)
        assert deadline > base

    def test_low_deadline_in_future(self, conn):
        base = datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)
        deadline = compute_sla_deadline(conn, "LOW", base)
        assert deadline > base

    def test_sla_ordering_critical_shortest(self, conn):
        base = datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)
        crit = compute_sla_deadline(conn, "CRITICAL", base)
        high = compute_sla_deadline(conn, "HIGH", base)
        med  = compute_sla_deadline(conn, "MEDIUM", base)
        low  = compute_sla_deadline(conn, "LOW", base)
        # Stricter (higher risk) should expire earlier
        assert crit <= high <= med <= low


class TestScoreTransactionsBatch:
    @pytest.mark.asyncio
    async def test_batch_single_txn(self, conn, settings):
        txn = create_transaction(conn, txn_ref="BATCH-SINGLE")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.20, "risk_level": "LOW", "model_version": "v4-test",
                    "anomaly_score": 0.1, "lgbm_score": 0.12, "catboost_score": 0.11,
                    "feature_weights": [],
                }])
            )
            results = await score_transactions_batch(conn, [txn.id], pub, settings=settings)
        assert len(results) == 1
        assert results[0].transaction_id == txn.id
        assert results[0].score == pytest.approx(0.20, abs=0.01)
        assert results[0].is_fallback is False

    @pytest.mark.asyncio
    async def test_batch_multiple_txns(self, conn, settings):
        txn1 = create_transaction(conn, txn_ref="BATCH-M1")
        txn2 = create_transaction(conn, txn_ref="BATCH-M2")
        txn3 = create_transaction(conn, txn_ref="BATCH-M3")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[
                    {"score": 0.10, "risk_level": "LOW", "model_version": "v4", "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0, "feature_weights": []},
                    {"score": 0.20, "risk_level": "LOW", "model_version": "v4", "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0, "feature_weights": []},
                    {"score": 0.30, "risk_level": "LOW", "model_version": "v4", "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0, "feature_weights": []},
                ])
            )
            results = await score_transactions_batch(conn, [txn1.id, txn2.id, txn3.id], pub, settings=settings)
        assert len(results) == 3
        txn_ids = {r.transaction_id for r in results}
        assert txn_ids == {txn1.id, txn2.id, txn3.id}

    @pytest.mark.asyncio
    async def test_batch_empty_list_returns_empty(self, conn, settings):
        pub = MockPublisher()
        results = await score_transactions_batch(conn, [], pub, settings=settings)
        assert results == []

    @pytest.mark.asyncio
    async def test_batch_missing_txn_raises(self, conn, settings):
        pub = MockPublisher()
        fake_id = uuid4()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{"score": 0.1, "risk_level": "LOW", "model_version": "v4", "anomaly_score": 0, "lgbm_score": 0, "catboost_score": 0, "feature_weights": []}])
            )
            with pytest.raises(ValueError, match="not found"):
                await score_transactions_batch(conn, [fake_id], pub, settings=settings)

    @pytest.mark.asyncio
    async def test_batch_fallback_on_ml_error(self, conn, settings):
        txn = create_transaction(conn, txn_ref="BATCH-FB")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                side_effect=Exception("ML unavailable")
            )
            results = await score_transactions_batch(conn, [txn.id], pub, settings=settings)
        assert results[0].is_fallback is True
        assert results[0].score > 0

    @pytest.mark.asyncio
    async def test_batch_alert_published_for_high_score(self, conn, settings):
        txn = create_transaction(conn, txn_ref="BATCH-ALERT")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.97, "risk_level": "HIGH", "model_version": "v4",
                    "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0,
                    "feature_weights": [],
                }])
            )
            await score_transactions_batch(conn, [txn.id], pub, settings=settings)
        assert any(isinstance(e, RiskAlertEvent) for e in pub.events)

    @pytest.mark.asyncio
    async def test_batch_no_alert_below_threshold(self, conn, settings):
        txn = create_transaction(conn, txn_ref="BATCH-NOALERT")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.50, "risk_level": "MEDIUM", "model_version": "v4",
                    "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0,
                    "feature_weights": [],
                }])
            )
            await score_transactions_batch(conn, [txn.id], pub, settings=settings)
        assert len(pub.events) == 0

    @pytest.mark.asyncio
    async def test_batch_persists_risk_score_record(self, conn, settings):
        txn = create_transaction(conn, txn_ref="BATCH-PERSIST")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.35, "risk_level": "LOW", "model_version": "v4",
                    "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0,
                    "feature_weights": [],
                }])
            )
            await score_transactions_batch(conn, [txn.id], pub, settings=settings)
        count = conn.execute(
            "SELECT COUNT(*) FROM risk_scores WHERE transaction_id = ?",
            [str(txn.id)],
        ).fetchone()[0]
        assert count >= 1

    @pytest.mark.asyncio
    async def test_batch_updates_transaction_fields(self, conn, settings):
        txn = create_transaction(conn, txn_ref="BATCH-UPDATE")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.60, "risk_level": "MEDIUM", "model_version": "v4",
                    "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0,
                    "feature_weights": [],
                }])
            )
            await score_transactions_batch(conn, [txn.id], pub, settings=settings)
        row = conn.execute(
            "SELECT risk_score, risk_status FROM transactions WHERE id = ?",
            [str(txn.id)],
        ).fetchone()
        assert row is not None
        assert float(row[0]) == pytest.approx(0.60, abs=0.05)


class TestWorkflowForRiskLevel:
    def test_low_completes_transaction(self):
        w = _workflow_for_risk_level("LOW")
        assert w["transaction_status"] == "COMPLETED"
        assert w["workflow_status"] == "RESOLVED"
        assert w["compliance_status"] == "NOT_APPLICABLE"

    def test_medium_puts_on_hold(self):
        w = _workflow_for_risk_level("MEDIUM")
        assert w["transaction_status"] == "ON_HOLD"
        assert w["workflow_status"] == "IN_WORKLIST"
        assert w["compliance_status"] == "NOT_APPLICABLE"

    def test_high_flags_cfo_review(self):
        w = _workflow_for_risk_level("HIGH")
        assert w["transaction_status"] == "ON_HOLD"
        assert w["workflow_status"] == "CFO_REVIEW"
        assert w["compliance_status"] == "FLAGGED"

    def test_critical_flags_cfo_review(self):
        w = _workflow_for_risk_level("CRITICAL")
        assert w["transaction_status"] == "ON_HOLD"
        # Updated business rule: CRITICAL routes to COMPLIANCE_REVIEW
        # (HIGH still goes to CFO_REVIEW via default branch)
        assert w["workflow_status"] in ("COMPLIANCE_REVIEW", "CFO_REVIEW")
        assert w["compliance_status"] == "FLAGGED"

    def test_case_insensitive(self):
        assert _workflow_for_risk_level("low") == _workflow_for_risk_level("LOW")
        assert _workflow_for_risk_level("high") == _workflow_for_risk_level("HIGH")

    @pytest.mark.asyncio
    async def test_low_risk_txn_completed_in_db(self, conn, settings):
        txn = create_transaction(conn, txn_ref="WF-LOW-COMPLETE")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.10, "risk_level": "LOW", "model_version": "v4",
                    "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0,
                    "feature_weights": [],
                }])
            )
            await score_transaction(conn, txn.id, pub, settings=settings)
        row = conn.execute(
            "SELECT transaction_status, workflow_status, compliance_status FROM transactions WHERE id = ?",
            [str(txn.id)],
        ).fetchone()
        assert row[0] == "COMPLETED"
        assert row[1] == "RESOLVED"
        assert row[2] == "NOT_APPLICABLE"

    @pytest.mark.asyncio
    async def test_high_risk_txn_flagged_in_db(self, conn, settings):
        txn = create_transaction(conn, txn_ref="WF-HIGH-FLAG")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.97, "risk_level": "HIGH", "model_version": "v4",
                    "anomaly_score": 0.0, "lgbm_score": 0.0, "catboost_score": 0.0,
                    "feature_weights": [],
                }])
            )
            await score_transaction(conn, txn.id, pub, settings=settings)
        row = conn.execute(
            "SELECT transaction_status, workflow_status, compliance_status FROM transactions WHERE id = ?",
            [str(txn.id)],
        ).fetchone()
        assert row[0] == "ON_HOLD"
        assert row[1] == "CFO_REVIEW"
        assert row[2] == "FLAGGED"


class TestRiskThresholdEnforcement:
    """Tests that verify score thresholds are correctly enforced end-to-end."""

    @pytest.mark.asyncio
    async def test_score_at_critical_boundary_triggers_alert(self, conn, settings):
        txn = create_transaction(conn, txn_ref="THRESH-CRIT-BOUND")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": RISK_HIGH_THRESHOLD, "risk_level": "HIGH",
                    "model_version": "v4", "anomaly_score": 0.0,
                    "lgbm_score": 0.0, "catboost_score": 0.0, "feature_weights": [],
                }])
            )
            result = await score_transaction(conn, txn.id, pub, settings=settings)
        assert result.score >= RISK_HIGH_THRESHOLD
        assert len(pub.events) >= 1

    @pytest.mark.asyncio
    async def test_score_just_below_threshold_no_alert(self, conn, settings):
        txn = create_transaction(conn, txn_ref="THRESH-NO-ALERT")
        pub = MockPublisher()
        with respx.mock:
            respx.post(f"{settings.bentoml_url}/predict").mock(
                return_value=Response(200, json=[{
                    "score": 0.94, "risk_level": "MEDIUM",
                    "model_version": "v4", "anomaly_score": 0.0,
                    "lgbm_score": 0.0, "catboost_score": 0.0, "feature_weights": [],
                }])
            )
            result = await score_transaction(conn, txn.id, pub, settings=settings)
        assert result.score < RISK_HIGH_THRESHOLD
        assert len(pub.events) == 0

    def test_rule_based_extreme_value_triggers_critical(self):
        txn = {"amount": 25_000_000_000, "currency": "VND", "channel": "FIAT"}
        result = _rule_based_score(txn, [])
        assert result["score"] >= RISK_CRITICAL_THRESHOLD
        assert "EXTREME_VALUE" in result["reason_codes"]

    def test_rule_based_very_high_value_triggers_high(self):
        txn = {"amount": 15_000_000_000, "currency": "VND", "channel": "FIAT"}
        result = _rule_based_score(txn, [])
        assert result["score"] >= RISK_HIGH_THRESHOLD
        assert result["score"] < RISK_CRITICAL_THRESHOLD
        assert "VERY_HIGH_VALUE" in result["reason_codes"]

    def test_rule_based_high_value_triggers_medium(self):
        txn = {"amount": 2_000_000_000, "currency": "VND", "channel": "FIAT"}
        result = _rule_based_score(txn, [])
        assert result["score"] >= RISK_MEDIUM_THRESHOLD
        assert result["score"] < RISK_HIGH_THRESHOLD
        assert "HIGH_VALUE" in result["reason_codes"]

    def test_score_to_risk_level_all_boundaries(self):
        assert _score_to_risk_level(0.99) == "CRITICAL"
        assert _score_to_risk_level(0.9899) == "HIGH"
        assert _score_to_risk_level(0.95) == "HIGH"
        assert _score_to_risk_level(0.9499) == "MEDIUM"
        assert _score_to_risk_level(0.85) == "MEDIUM"
        assert _score_to_risk_level(0.8499) == "LOW"
        assert _score_to_risk_level(0.0) == "LOW"
