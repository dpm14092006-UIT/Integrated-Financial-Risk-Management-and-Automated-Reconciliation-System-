"""Phase 2 + 3 AI engine tests — Fuzzy blacklist, drift, model lifecycle, feedback."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services.drift_monitor_service import (
    BASELINE_DISTRIBUTION,
    DriftReport,
    compute_psi,
    hourly_drift_check,
)
from app.services.ml_lifecycle_service import (
    get_canary_model,
    get_feedback_metrics,
    get_production_model,
    get_threshold,
    list_feedback,
    list_models,
    list_thresholds,
    promote_to_canary,
    promote_to_production,
    promote_to_shadow,
    register_model,
    rollback_to,
    route_to_canary,
    submit_review_feedback,
    update_threshold,
)
from app.services.pre_screening_service import fuzzy_check_name_blacklist


# ─────────────────────────────────────────────────────────────────────────────
# B2 — Fuzzy blacklist matching
# ─────────────────────────────────────────────────────────────────────────────

class TestFuzzyBlacklist:
    def _seed_name(self, conn, name="John Smith Sanctioned",
                    list_name="OFAC", severity="CRITICAL"):
        from uuid import uuid4
        conn.execute(
            """INSERT INTO blacklist_entries
               (id, entry_type, value, list_name, reason, severity, is_active, added_by, added_at)
               VALUES (?, 'NAME_FUZZY', ?, ?, 'Test', ?, TRUE, 'test', CURRENT_TIMESTAMP)""",
            [str(uuid4()), name, list_name, severity],
        )

    def test_exact_match_found(self, conn):
        self._seed_name(conn, "John Smith Sanctioned")
        hits = fuzzy_check_name_blacklist(conn, "John Smith Sanctioned")
        assert len(hits) == 1
        assert hits[0]["similarity"] == 100

    def test_typo_match(self, conn):
        self._seed_name(conn, "John Smith Sanctioned")
        hits = fuzzy_check_name_blacklist(conn, "Jhon Smit Sanctionned", similarity_threshold=80)
        assert len(hits) >= 1
        assert hits[0]["similarity"] >= 80

    def test_word_reorder_match(self, conn):
        self._seed_name(conn, "John Smith")
        hits = fuzzy_check_name_blacklist(conn, "Smith John", similarity_threshold=85)
        # token_sort_ratio handles word reorder
        assert len(hits) >= 1

    def test_vietnamese_accent_normalization(self, conn):
        self._seed_name(conn, "Nguyễn Văn A", list_name="SBV_WATCHLIST")
        hits = fuzzy_check_name_blacklist(conn, "Nguyen Van A", similarity_threshold=85)
        assert len(hits) >= 1

    def test_no_match_returns_empty(self, conn):
        self._seed_name(conn, "John Smith Sanctioned")
        hits = fuzzy_check_name_blacklist(conn, "Completely Different Person")
        assert hits == []

    def test_empty_name_returns_empty(self, conn):
        hits = fuzzy_check_name_blacklist(conn, "")
        assert hits == []


# ─────────────────────────────────────────────────────────────────────────────
# B3 — Drift monitoring
# ─────────────────────────────────────────────────────────────────────────────

class TestPSIComputation:
    def test_psi_zero_when_identical_distributions(self):
        actual = {"LOW": 0.85, "MEDIUM": 0.10, "HIGH": 0.04, "CRITICAL": 0.01}
        psi = compute_psi(actual, BASELINE_DISTRIBUTION)
        assert psi < 0.001  # near zero

    def test_psi_high_when_distributions_differ(self):
        # Shift everything to CRITICAL
        actual = {"LOW": 0.10, "MEDIUM": 0.10, "HIGH": 0.10, "CRITICAL": 0.70}
        psi = compute_psi(actual, BASELINE_DISTRIBUTION)
        assert psi > 0.25  # severe drift threshold

    def test_psi_handles_zero_buckets(self):
        actual = {"LOW": 1.0, "MEDIUM": 0.0, "HIGH": 0.0, "CRITICAL": 0.0}
        psi = compute_psi(actual, BASELINE_DISTRIBUTION)
        # Doesn't crash on log(0)
        assert psi > 0


class TestDriftCheck:
    def _seed_score(self, conn, score: float, is_fallback: bool = False,
                     hours_ago: int = 0):
        conn.execute(
            """INSERT INTO risk_scores
               (id, transaction_id, score, risk_level, reason_codes, is_fallback,
                model_version, scored_at)
               VALUES (?, ?, ?, 'COMPUTED', '[]', ?, 'test_v1', ?)""",
            [str(uuid4()), str(uuid4()), score, is_fallback,
             datetime.now(timezone.utc) - timedelta(hours=hours_ago)],
        )

    def test_drift_ok_when_distribution_normal(self, conn):
        # 85 LOW + 10 MED + 4 HIGH + 1 CRIT = matches baseline
        for _ in range(85):
            self._seed_score(conn, 0.50)
        for _ in range(10):
            self._seed_score(conn, 0.88)
        for _ in range(4):
            self._seed_score(conn, 0.96)
        for _ in range(1):
            self._seed_score(conn, 0.995)
        report = hourly_drift_check(conn, window_hours=1)
        assert report.severity == "OK"
        assert report.sample_size == 100

    def test_drift_alert_when_critical_spike(self, conn):
        # 50% CRITICAL — way above baseline 1%
        for _ in range(50):
            self._seed_score(conn, 0.50)
        for _ in range(50):
            self._seed_score(conn, 0.995)
        report = hourly_drift_check(conn, window_hours=1)
        assert report.severity == "ALERT"
        assert report.psi >= 0.25

    def test_drift_alert_on_high_fallback_rate(self, conn):
        # 50% fallback — ML engine likely down
        for _ in range(50):
            self._seed_score(conn, 0.50, is_fallback=True)
        for _ in range(50):
            self._seed_score(conn, 0.50, is_fallback=False)
        report = hourly_drift_check(conn, window_hours=1)
        assert report.severity == "ALERT"
        assert report.fallback_rate >= 0.30

    def test_drift_skipped_when_sample_too_small(self, conn):
        # Only 5 samples — below min_sample_size=30
        for _ in range(5):
            self._seed_score(conn, 0.50)
        report = hourly_drift_check(conn, window_hours=1)
        assert report.severity == "OK"
        assert "Sample too small" in report.findings[0]


# ─────────────────────────────────────────────────────────────────────────────
# C1 — Model Registry & Lifecycle
# ─────────────────────────────────────────────────────────────────────────────

class TestModelRegistry:
    def test_seeded_production_model_exists(self, conn):
        prod = get_production_model(conn)
        assert prod is not None
        assert prod["status"] == "PRODUCTION"
        assert prod["canary_traffic_pct"] == 100

    def test_register_new_candidate(self, conn):
        version = f"test_{uuid4().hex[:8]}"
        model = register_model(
            conn, version=version, model_dir=f"ai-engine/models/{version}",
            auc=0.99, f1=0.55, notes="Test registration",
            registered_by="ml_engineer@psp.vn",
        )
        assert model["status"] == "CANDIDATE"
        assert model["canary_traffic_pct"] == 0

    def test_duplicate_version_raises_409(self, conn):
        version = f"dup_{uuid4().hex[:8]}"
        register_model(conn, version=version, model_dir="dir1",
                        registered_by="ml@psp.vn")
        with pytest.raises(HTTPException) as exc_info:
            register_model(conn, version=version, model_dir="dir2",
                            registered_by="ml@psp.vn")
        assert exc_info.value.status_code == 409

    def test_promote_lifecycle_candidate_to_production(self, conn):
        version = f"lc_{uuid4().hex[:8]}"
        register_model(conn, version=version, model_dir=f"dir/{version}",
                        registered_by="ml@psp.vn")

        # CANDIDATE → SHADOW
        s = promote_to_shadow(conn, version, promoted_by="ml@psp.vn")
        assert s["status"] == "SHADOW"
        assert s["canary_traffic_pct"] == 0

        # SHADOW → CANARY 10%
        c = promote_to_canary(conn, version, traffic_pct=10, promoted_by="ml@psp.vn")
        assert c["status"] == "CANARY"
        assert c["canary_traffic_pct"] == 10

        # CANARY → PRODUCTION
        p = promote_to_production(conn, version, promoted_by="ml@psp.vn")
        assert p["status"] == "PRODUCTION"
        assert p["canary_traffic_pct"] == 100

        # Previous PRODUCTION should be RETIRED
        old_prod = conn.execute(
            "SELECT status FROM ml_model_registry WHERE version = 'v4_20m_2026_05'"
        ).fetchone()
        assert old_prod[0] == "RETIRED"

    def test_canary_traffic_pct_validation(self, conn):
        version = f"canary_{uuid4().hex[:8]}"
        register_model(conn, version=version, model_dir="dir",
                        registered_by="ml@psp.vn")
        with pytest.raises(HTTPException) as exc_info:
            promote_to_canary(conn, version, traffic_pct=51, promoted_by="ml@psp.vn")
        assert exc_info.value.status_code == 422

    def test_rollback_to_retired_model(self, conn):
        # Register and promote v1 to PROD
        v1 = f"rb_v1_{uuid4().hex[:6]}"
        register_model(conn, version=v1, model_dir="d1", registered_by="ml@psp.vn")
        promote_to_production(conn, v1, promoted_by="ml@psp.vn")

        # Register and promote v2 to PROD (v1 → RETIRED)
        v2 = f"rb_v2_{uuid4().hex[:6]}"
        register_model(conn, version=v2, model_dir="d2", registered_by="ml@psp.vn")
        promote_to_production(conn, v2, promoted_by="ml@psp.vn")

        # Rollback to v1
        rolled = rollback_to(conn, v1, performed_by="ml@psp.vn",
                              reason="v2 has high false-positive rate")
        assert rolled["status"] == "PRODUCTION"
        # v2 should now be RETIRED
        v2_status = conn.execute(
            "SELECT status FROM ml_model_registry WHERE version = ?", [v2]
        ).fetchone()[0]
        assert v2_status == "RETIRED"


class TestCanaryRouting:
    def test_route_to_canary_at_0pct_never_routes(self):
        for i in range(100):
            assert route_to_canary(uuid4(), 0) is False

    def test_route_to_canary_at_100pct_always_routes(self):
        for i in range(100):
            assert route_to_canary(uuid4(), 100) is True

    def test_canary_routing_distribution(self):
        # Hash-based routing should be ~5% at canary_pct=5
        hits = sum(1 for _ in range(10000) if route_to_canary(uuid4(), 5))
        # Tolerance: 3-7%
        assert 300 <= hits <= 700

    def test_canary_routing_deterministic(self):
        # Same txn_id → same routing decision
        txn = uuid4()
        results = [route_to_canary(txn, 50) for _ in range(10)]
        assert len(set(results)) == 1  # all same


# ─────────────────────────────────────────────────────────────────────────────
# C3 — Feedback Loop
# ─────────────────────────────────────────────────────────────────────────────

class TestFeedbackLoop:
    def test_submit_valid_feedback(self, conn):
        txn_id = uuid4()
        feedback = submit_review_feedback(
            conn, transaction_id=txn_id,
            analyst_decision="TRUE_POSITIVE",
            reviewer="analyst@psp.vn",
            notes="Confirmed fraud via merchant report",
        )
        assert feedback["analyst_decision"] == "TRUE_POSITIVE"

    def test_invalid_decision_raises_422(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            submit_review_feedback(
                conn, transaction_id=uuid4(),
                analyst_decision="MAYBE",
                reviewer="analyst@psp.vn",
            )
        assert exc_info.value.status_code == 422

    def test_metrics_compute_precision_recall(self, conn):
        # 10 TP, 5 FP, 80 TN, 5 FN
        from uuid import uuid4 as _uuid
        for _ in range(10):
            submit_review_feedback(conn, transaction_id=_uuid(),
                                    analyst_decision="TRUE_POSITIVE",
                                    reviewer="a@psp.vn")
        for _ in range(5):
            submit_review_feedback(conn, transaction_id=_uuid(),
                                    analyst_decision="FALSE_POSITIVE",
                                    reviewer="a@psp.vn")
        for _ in range(80):
            submit_review_feedback(conn, transaction_id=_uuid(),
                                    analyst_decision="TRUE_NEGATIVE",
                                    reviewer="a@psp.vn")
        for _ in range(5):
            submit_review_feedback(conn, transaction_id=_uuid(),
                                    analyst_decision="FALSE_NEGATIVE",
                                    reviewer="a@psp.vn")

        m = get_feedback_metrics(conn, days=30)
        # Precision = TP / (TP+FP) = 10/15 ≈ 0.667
        assert abs(m["precision"] - 10 / 15) < 0.01
        # Recall = TP / (TP+FN) = 10/15 ≈ 0.667
        assert abs(m["recall"] - 10 / 15) < 0.01
        assert m["total_reviews"] == 100

    def test_list_feedback_with_filter(self, conn):
        for _ in range(3):
            submit_review_feedback(
                conn, transaction_id=uuid4(),
                analyst_decision="FALSE_POSITIVE",
                reviewer="a@psp.vn",
            )
        results = list_feedback(conn, decision_filter="FALSE_POSITIVE")
        assert all(r["analyst_decision"] == "FALSE_POSITIVE" for r in results)
        assert len(results) >= 3


# ─────────────────────────────────────────────────────────────────────────────
# C4 — Threshold Single Source of Truth
# ─────────────────────────────────────────────────────────────────────────────

class TestThresholdSSOT:
    def test_seeded_thresholds_exist(self, conn):
        thresholds = list_thresholds(conn)
        names = {t["name"] for t in thresholds}
        assert {"LOW", "MEDIUM", "HIGH", "CRITICAL"}.issubset(names)

    def test_seeded_values_match_backend(self, conn):
        # Verify the seeded values match the constants in risk_service.py
        assert get_threshold(conn, "MEDIUM") == 0.85
        assert get_threshold(conn, "HIGH") == 0.95
        assert get_threshold(conn, "CRITICAL") == 0.99

    def test_update_threshold(self, conn):
        result = update_threshold(
            conn, name="HIGH", threshold=0.93,
            updated_by="cfo@psp.vn",
        )
        assert result["threshold"] == 0.93
        assert result["previous"] == 0.95

    def test_threshold_out_of_range_raises_422(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            update_threshold(conn, name="HIGH", threshold=1.5,
                              updated_by="cfo@psp.vn")
        assert exc_info.value.status_code == 422

    def test_threshold_default_fallback(self, conn):
        result = get_threshold(conn, "NONEXISTENT", default=0.5)
        assert result == 0.5

    def test_threshold_missing_no_default_raises_404(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            get_threshold(conn, "NONEXISTENT")
        assert exc_info.value.status_code == 404
