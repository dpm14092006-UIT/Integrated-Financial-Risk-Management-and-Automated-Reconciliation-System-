"""Phase 4 Batch D/E/F tests — Temporal, Biometrics, Streaming, Online, AutoML, Federated."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.services.ai_phase4_service import (
    DeviceFingerprint,
    FederatedUpdate,
    OnlineFeatureNormalizer,
    StreamingFeatureStore,
    TemporalFeatures,
    WelfordStatistics,
    aggregate_federated_updates,
    compute_device_risk_score,
    extract_temporal_features,
    fingerprint_hash,
    get_stream_store,
    random_search_thresholds,
    temporal_anomaly_score,
    welford_update,
)


# ─────────────────────────────────────────────────────────────────────────────
# Gap 2 — Temporal/Sequential Modeling
# ─────────────────────────────────────────────────────────────────────────────

class TestTemporalFeatures:
    def test_no_history_returns_zero_features(self, conn):
        feats = extract_temporal_features(conn, counterparty_account="NEW_ACC")
        assert feats.sequence_length == 0
        assert feats.amount_sequence == []
        assert feats.velocity_trend == 0.0

    def test_extracts_amount_sequence(self, conn):
        account = f"TEMP-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        amounts = [1_000_000, 2_000_000, 5_000_000, 10_000_000, 20_000_000]
        for i, amt in enumerate(amounts):
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, transaction_status, created_at)
                   VALUES (?, ?, ?, ?, 'VND', 'FIAT', 'INBOUND', 'VCB',
                           ?, 'POSTED', ?)""",
                [str(uuid4()), f"T-{i}-{uuid4().hex[:4]}",
                 now - timedelta(hours=10 - i * 2), amt, account, now],
            )
        feats = extract_temporal_features(conn, counterparty_account=account, end_time=now)
        assert feats.sequence_length == 5
        # Amounts log-normalized
        assert all(a > 0 for a in feats.amount_sequence)
        # Increasing amounts → positive velocity trend
        assert feats.velocity_trend > 0
        # Interval sequence has n-1 values
        assert len(feats.interval_sequence) == 4

    def test_cyclic_features_in_range(self, conn):
        account = f"CYC-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        for i in range(3):
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, transaction_status, created_at)
                   VALUES (?, ?, ?, 1000000, 'VND', 'FIAT', 'INBOUND', 'VCB',
                           ?, 'POSTED', ?)""",
                [str(uuid4()), f"C-{i}-{uuid4().hex[:4]}", now, account, now],
            )
        feats = extract_temporal_features(conn, counterparty_account=account)
        # sin and cos should be in [-1, 1]
        for v in feats.cyclic_hour_features + feats.cyclic_dow_features:
            assert -1.0 <= v <= 1.0


class TestTemporalAnomalyScore:
    def test_cold_start_neutral(self):
        feats = TemporalFeatures(
            account="cold", sequence_length=0,
            amount_sequence=[], interval_sequence=[],
            velocity_trend=0, amount_volatility=0,
            cyclic_hour_features=[0, 0], cyclic_dow_features=[0, 0],
            burst_score=0, novelty_score=0,
        )
        assert temporal_anomaly_score(feats) == 0.5

    def test_high_novelty_layered_pattern_high_score(self):
        feats = TemporalFeatures(
            account="lay", sequence_length=20,
            amount_sequence=[5.0] * 20, interval_sequence=[60] * 19,
            velocity_trend=0.5, amount_volatility=1.5,
            cyclic_hour_features=[0, 0], cyclic_dow_features=[0, 0],
            burst_score=0.8, novelty_score=0.9,
        )
        score = temporal_anomaly_score(feats)
        assert score >= 0.5  # multiple high-risk indicators


# ─────────────────────────────────────────────────────────────────────────────
# Gap 5 — Behavioral Biometrics
# ─────────────────────────────────────────────────────────────────────────────

class TestDeviceRiskScore:
    def test_clean_device_low_score(self):
        fp = DeviceFingerprint(
            user_agent="Mozilla/5.0", canvas_hash="abc123",
            keystroke_dwell_ms_avg=150, mouse_velocity_avg=200,
            session_duration_seconds=120,
        )
        score, reasons = compute_device_risk_score(fp)
        assert score < 0.3
        assert len(reasons) == 0

    def test_tor_detected_high_score(self):
        fp = DeviceFingerprint(is_tor=True, ip_country="VN")
        score, reasons = compute_device_risk_score(fp)
        assert score >= 0.5
        assert "DEVICE_TOR_DETECTED" in reasons

    def test_bot_like_keystroke_flagged(self):
        fp = DeviceFingerprint(keystroke_dwell_ms_avg=20)
        score, reasons = compute_device_risk_score(fp)
        assert "DEVICE_KEYSTROKE_BOT_LIKE" in reasons

    def test_country_change_detected(self):
        new_fp = DeviceFingerprint(ip_country="RU")
        history = [DeviceFingerprint(ip_country="VN")] * 3
        score, reasons = compute_device_risk_score(new_fp, history)
        assert "DEVICE_COUNTRY_CHANGED" in reasons

    def test_new_canvas_fingerprint(self):
        new_fp = DeviceFingerprint(canvas_hash="NEW_HASH")
        history = [DeviceFingerprint(canvas_hash="OLD_HASH")] * 2
        score, reasons = compute_device_risk_score(new_fp, history)
        assert "DEVICE_NEW_CANVAS_FINGERPRINT" in reasons


class TestFingerprintHash:
    def test_deterministic_hash(self):
        fp1 = DeviceFingerprint(user_agent="X", canvas_hash="A", screen_resolution="1920x1080")
        fp2 = DeviceFingerprint(user_agent="X", canvas_hash="A", screen_resolution="1920x1080")
        assert fingerprint_hash(fp1) == fingerprint_hash(fp2)

    def test_different_fps_different_hash(self):
        fp1 = DeviceFingerprint(user_agent="X", canvas_hash="A")
        fp2 = DeviceFingerprint(user_agent="Y", canvas_hash="A")
        assert fingerprint_hash(fp1) != fingerprint_hash(fp2)


# ─────────────────────────────────────────────────────────────────────────────
# Gap 4 — Real-time Streaming Feature Store
# ─────────────────────────────────────────────────────────────────────────────

class TestStreamingFeatureStore:
    def test_empty_store_returns_zeros(self):
        store = StreamingFeatureStore(window_minutes=60)
        feats = store.get_features("NEW_ACC")
        assert feats["count"] == 0.0

    def test_ingest_accumulates(self):
        store = StreamingFeatureStore(window_minutes=60)
        now = datetime.now(timezone.utc)
        store.ingest(account="A", amount=100, currency="VND", timestamp=now)
        store.ingest(account="A", amount=200, currency="VND", timestamp=now)
        store.ingest(account="A", amount=300, currency="USD", timestamp=now)
        feats = store.get_features("A", now=now)
        assert feats["count"] == 3.0
        assert feats["sum_amount"] == 600.0
        assert feats["max_amount"] == 300.0
        assert feats["distinct_currencies"] == 2.0

    def test_window_eviction(self):
        store = StreamingFeatureStore(window_minutes=10)
        now = datetime.now(timezone.utc)
        # Old event (15 min ago) should be evicted
        store.ingest(account="A", amount=100, currency="VND",
                     timestamp=now - timedelta(minutes=15))
        # Fresh event
        store.ingest(account="A", amount=200, currency="VND", timestamp=now)
        feats = store.get_features("A", now=now)
        assert feats["count"] == 1.0  # only the fresh one
        assert feats["sum_amount"] == 200.0

    def test_per_account_isolation(self):
        store = StreamingFeatureStore()
        now = datetime.now(timezone.utc)
        store.ingest(account="A", amount=100, currency="VND", timestamp=now)
        store.ingest(account="B", amount=999, currency="VND", timestamp=now)
        assert store.get_features("A", now=now)["count"] == 1.0
        assert store.get_features("B", now=now)["count"] == 1.0


# ─────────────────────────────────────────────────────────────────────────────
# Gap 10 — Online Incremental Learning (Welford statistics)
# ─────────────────────────────────────────────────────────────────────────────

class TestWelfordUpdate:
    def test_single_value(self):
        s = WelfordStatistics()
        s = welford_update(s, 5.0)
        assert s.count == 1
        assert s.mean == 5.0

    def test_running_mean(self):
        s = WelfordStatistics()
        values = [1.0, 2.0, 3.0, 4.0, 5.0]
        for v in values:
            s = welford_update(s, v)
        assert abs(s.mean - 3.0) < 1e-9

    def test_running_variance(self):
        s = WelfordStatistics()
        values = [1.0, 2.0, 3.0, 4.0, 5.0]
        for v in values:
            s = welford_update(s, v)
        # Sample variance of [1,2,3,4,5] = 2.5
        assert abs(s.variance - 2.5) < 1e-9
        assert abs(s.stddev - (2.5 ** 0.5)) < 1e-9


class TestOnlineFeatureNormalizer:
    def test_normalize_after_history(self):
        norm = OnlineFeatureNormalizer()
        # Train on values 0..10
        for v in range(11):
            norm.update("amount", float(v))
        # Now normalize a new value
        z = norm.normalize("amount", 5.0)  # 5 is the mean, z ≈ 0
        assert abs(z) < 0.5

    def test_normalize_extreme_value(self):
        norm = OnlineFeatureNormalizer()
        for v in range(100):
            norm.update("x", float(v % 10))
        z_extreme = norm.normalize("x", 100.0)
        assert z_extreme > 3  # large positive z-score

    def test_normalize_before_history_returns_raw(self):
        norm = OnlineFeatureNormalizer()
        norm.update("y", 5.0)  # only 1 sample
        z = norm.normalize("y", 10.0)
        # Insufficient data → return raw value
        assert z == 10.0


# ─────────────────────────────────────────────────────────────────────────────
# Gap 9 — AutoML / Random Search Threshold
# ─────────────────────────────────────────────────────────────────────────────

class TestRandomSearchThresholds:
    def test_finds_threshold_for_separable_data(self):
        # Perfectly separable: scores < 0.5 = label 0, scores >= 0.5 = label 1
        scores = [0.1, 0.2, 0.3, 0.6, 0.7, 0.8]
        labels = [0, 0, 0, 1, 1, 1]
        result = random_search_thresholds(scores, labels, n_trials=50, seed=42)
        # F1 should be close to 1.0 since data separable
        assert result["best_f1"] >= 0.9
        # Threshold should be around 0.5
        assert 0.4 <= result["best_threshold"] <= 0.7

    def test_empty_data_returns_default(self):
        result = random_search_thresholds([], [])
        assert result["best_threshold"] == 0.5
        assert result["trials"] == 0


# ─────────────────────────────────────────────────────────────────────────────
# Gap 13 — Federated Learning Aggregation
# ─────────────────────────────────────────────────────────────────────────────

class TestFederatedAggregation:
    def test_single_partner_returns_their_weights(self):
        now = datetime.now(timezone.utc)
        update = FederatedUpdate(
            partner_id="PARTNER_A", weights=[1.0, 2.0, 3.0],
            num_samples=100, submitted_at=now,
        )
        agg, meta = aggregate_federated_updates([update], differential_privacy_epsilon=0)
        # With no DP noise, single partner = their weights
        assert agg == [1.0, 2.0, 3.0]
        assert meta["num_partners"] == 1
        assert meta["total_samples"] == 100

    def test_two_partners_weighted_average(self):
        now = datetime.now(timezone.utc)
        a = FederatedUpdate("A", [1.0, 1.0], 100, now)
        b = FederatedUpdate("B", [3.0, 3.0], 300, now)
        agg, meta = aggregate_federated_updates([a, b], differential_privacy_epsilon=0)
        # Weighted: (100*1 + 300*3) / 400 = 1000/400 = 2.5
        assert abs(agg[0] - 2.5) < 1e-9
        assert abs(agg[1] - 2.5) < 1e-9

    def test_dimension_mismatch_raises(self):
        now = datetime.now(timezone.utc)
        with pytest.raises(ValueError):
            aggregate_federated_updates([
                FederatedUpdate("A", [1.0, 2.0], 10, now),
                FederatedUpdate("B", [1.0, 2.0, 3.0], 10, now),
            ])

    def test_empty_returns_empty(self):
        agg, meta = aggregate_federated_updates([])
        assert agg == []
        assert meta["num_partners"] == 0

    def test_dp_adds_noise(self):
        """Differential privacy should perturb the result slightly."""
        now = datetime.now(timezone.utc)
        update = FederatedUpdate("A", [1.0, 2.0, 3.0], 100, now)
        agg_no_dp, _ = aggregate_federated_updates([update], differential_privacy_epsilon=0)
        agg_dp, _ = aggregate_federated_updates([update], differential_privacy_epsilon=0.1)
        # DP version should differ from no-DP version
        assert agg_dp != agg_no_dp
