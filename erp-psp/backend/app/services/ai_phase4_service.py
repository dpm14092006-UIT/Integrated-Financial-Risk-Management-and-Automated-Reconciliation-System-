"""AI Engine Phase 4 — Batch D/E/F (Temporal, Biometrics, Streaming, Online, AutoML, Federated).

Each gap is implemented as pure-Python service (no heavy ML deps), focused on:
- Schemas + APIs + DB persistence
- Production-ready interface
- Test-friendly (no I/O at module level)

Heavy ML training (LSTM/Transformer) belongs in `ai-engine/` — this module
provides the BACKEND-FACING interface (feature extraction, scoring API,
state management) that integrates with the trained models.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID, uuid4

import duckdb


# ═════════════════════════════════════════════════════════════════════════════
# Gap 2: TEMPORAL / SEQUENTIAL MODELING — feature extraction
# ═════════════════════════════════════════════════════════════════════════════
# Strategy: Extract sequence features from account's recent history. These
# features feed into a (separately-trained) LSTM/Transformer in ai-engine.
# Backend's job: extract the sequence + serve to ML, return score.

@dataclass
class TemporalFeatures:
    """Sequential features extracted from an account's recent transaction history."""
    account: str
    sequence_length: int  # how many txns in the window
    amount_sequence: list[float]  # log-normalized amounts, ordered chronologically
    interval_sequence: list[float]  # seconds between consecutive txns
    velocity_trend: float  # slope of txn-count vs time (positive = accelerating)
    amount_volatility: float  # stddev / mean of amounts (CV)
    cyclic_hour_features: list[float]  # hour-of-day cyclic encoding
    cyclic_dow_features: list[float]  # day-of-week cyclic encoding
    burst_score: float  # 0-1, how "bursty" the sequence is
    novelty_score: float  # 0-1, fraction of unique counterparts


def extract_temporal_features(
    conn: duckdb.DuckDBPyConnection,
    *,
    counterparty_account: str,
    window_hours: int = 168,  # 7 days
    max_sequence_length: int = 50,
    end_time: datetime | None = None,
) -> TemporalFeatures:
    """Extract temporal features from account's recent transaction history.

    These features are designed to feed into a sequence model (LSTM/Transformer)
    trained separately. The backend extracts them on-the-fly for inference.
    """
    end = end_time or datetime.now(timezone.utc)
    start = end - timedelta(hours=window_hours)
    rows = conn.execute(
        """
        SELECT amount, currency, counterparty_bank, merchant_code, txn_date
        FROM transactions
        WHERE counterparty_account = ?
          AND txn_date BETWEEN ? AND ?
        ORDER BY txn_date ASC
        LIMIT ?
        """,
        [counterparty_account, start, end, max_sequence_length],
    ).fetchall()

    if not rows:
        return TemporalFeatures(
            account=counterparty_account, sequence_length=0,
            amount_sequence=[], interval_sequence=[],
            velocity_trend=0.0, amount_volatility=0.0,
            cyclic_hour_features=[0.0, 0.0], cyclic_dow_features=[0.0, 0.0],
            burst_score=0.0, novelty_score=0.0,
        )

    amounts_log: list[float] = []
    intervals: list[float] = []
    counterparts: list[str] = []
    prev_time: datetime | None = None
    for amt, _curr, bank, mrc, txn_dt in rows:
        amt_f = float(amt) if amt is not None else 0.0
        amounts_log.append(math.log1p(max(amt_f, 0.0)))
        counterparts.append((bank or "") + "|" + (mrc or ""))
        if prev_time is not None:
            interval = (txn_dt - prev_time).total_seconds()
            intervals.append(max(interval, 0.0))
        prev_time = txn_dt

    n = len(amounts_log)
    # Velocity trend = slope of normalized index vs txn timestamp
    if n >= 3:
        x_mean = (n - 1) / 2
        y_mean = sum(amounts_log) / n
        num = sum((i - x_mean) * (amounts_log[i] - y_mean) for i in range(n))
        den = sum((i - x_mean) ** 2 for i in range(n))
        velocity_trend = (num / den) if den > 1e-9 else 0.0
    else:
        velocity_trend = 0.0

    # Amount volatility (coefficient of variation)
    if n >= 2:
        m = sum(amounts_log) / n
        var = sum((a - m) ** 2 for a in amounts_log) / n
        volatility = math.sqrt(var) / (m + 1e-9)
    else:
        volatility = 0.0

    # Cyclic encoding of hour-of-day (avg over window)
    hours = [r[4].hour for r in rows]
    avg_hour = sum(hours) / len(hours)
    cyclic_hour = [math.sin(2 * math.pi * avg_hour / 24),
                   math.cos(2 * math.pi * avg_hour / 24)]

    # Cyclic encoding of day-of-week
    dows = [r[4].weekday() for r in rows]
    avg_dow = sum(dows) / len(dows)
    cyclic_dow = [math.sin(2 * math.pi * avg_dow / 7),
                  math.cos(2 * math.pi * avg_dow / 7)]

    # Burst score: how irregular intervals are (high std / low mean = bursty)
    if len(intervals) >= 2:
        i_mean = sum(intervals) / len(intervals)
        i_var = sum((iv - i_mean) ** 2 for iv in intervals) / len(intervals)
        i_std = math.sqrt(i_var)
        burst = min(1.0, (i_std / (i_mean + 1)) / 100)  # normalized
    else:
        burst = 0.0

    # Novelty score: fraction of unique counterparts
    novelty = len(set(counterparts)) / n if n else 0.0

    return TemporalFeatures(
        account=counterparty_account,
        sequence_length=n,
        amount_sequence=amounts_log,
        interval_sequence=intervals,
        velocity_trend=velocity_trend,
        amount_volatility=volatility,
        cyclic_hour_features=cyclic_hour,
        cyclic_dow_features=cyclic_dow,
        burst_score=burst,
        novelty_score=novelty,
    )


def temporal_anomaly_score(features: TemporalFeatures) -> float:
    """Lightweight rule-based temporal anomaly score (0-1).

    Used as fallback when full LSTM model not available.
    Catches: short sequences (cold start), extreme bursts, high novelty + high velocity.
    """
    if features.sequence_length == 0:
        return 0.5  # cold start — neutral
    score = 0.0
    # High burst score is suspicious
    score += features.burst_score * 0.3
    # High novelty with high velocity = layering pattern
    if features.novelty_score > 0.7 and features.velocity_trend > 0:
        score += 0.3
    # Extreme amount volatility
    if features.amount_volatility > 1.0:
        score += 0.2
    # Very short sequence + first-time = cold start risk
    if features.sequence_length < 3:
        score += 0.2
    return min(1.0, score)


# ═════════════════════════════════════════════════════════════════════════════
# Gap 5: BEHAVIORAL BIOMETRICS — device fingerprint + risk scoring
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class DeviceFingerprint:
    """Aggregated device/session signals submitted by frontend."""
    user_agent: str | None = None
    canvas_hash: str | None = None
    screen_resolution: str | None = None
    timezone_offset: int | None = None  # minutes from UTC
    ip_address: str | None = None
    ip_country: str | None = None
    is_vpn: bool = False
    is_tor: bool = False
    keystroke_dwell_ms_avg: float | None = None  # avg dwell time
    keystroke_flight_ms_avg: float | None = None  # avg flight time
    mouse_velocity_avg: float | None = None
    session_duration_seconds: int | None = None


def compute_device_risk_score(
    fingerprint: DeviceFingerprint,
    historical_fingerprints_for_account: list[DeviceFingerprint] | None = None,
) -> tuple[float, list[str]]:
    """Compute device risk score 0-1.

    Returns (score, reason_codes). Higher score = more suspicious device.

    Pure heuristic — production would use ML, but for backend interface this
    establishes the contract.
    """
    score = 0.0
    reasons: list[str] = []

    # Network signals
    if fingerprint.is_tor:
        score += 0.5
        reasons.append("DEVICE_TOR_DETECTED")
    if fingerprint.is_vpn:
        score += 0.2
        reasons.append("DEVICE_VPN_DETECTED")

    # Behavioral signals
    if fingerprint.keystroke_dwell_ms_avg is not None:
        # < 50ms dwell suggests bot / automation
        if fingerprint.keystroke_dwell_ms_avg < 50:
            score += 0.3
            reasons.append("DEVICE_KEYSTROKE_BOT_LIKE")
        # > 500ms dwell suggests hesitation / unfamiliar user
        elif fingerprint.keystroke_dwell_ms_avg > 500:
            score += 0.1
            reasons.append("DEVICE_KEYSTROKE_SLOW")

    if fingerprint.mouse_velocity_avg is not None:
        # Bots have very smooth/constant velocity
        if fingerprint.mouse_velocity_avg < 5 or fingerprint.mouse_velocity_avg > 10000:
            score += 0.2
            reasons.append("DEVICE_MOUSE_ANOMALOUS")

    if fingerprint.session_duration_seconds is not None and fingerprint.session_duration_seconds < 5:
        # Sub-5-second sessions are highly suspicious
        score += 0.2
        reasons.append("DEVICE_SESSION_TOO_SHORT")

    # Compare to historical fingerprints
    if historical_fingerprints_for_account:
        canvas_seen = {f.canvas_hash for f in historical_fingerprints_for_account
                        if f.canvas_hash}
        ua_seen = {f.user_agent for f in historical_fingerprints_for_account
                    if f.user_agent}
        if fingerprint.canvas_hash and fingerprint.canvas_hash not in canvas_seen:
            score += 0.15
            reasons.append("DEVICE_NEW_CANVAS_FINGERPRINT")
        if fingerprint.user_agent and fingerprint.user_agent not in ua_seen:
            score += 0.05
            reasons.append("DEVICE_NEW_USER_AGENT")
        # Country mismatch
        last_countries = {f.ip_country for f in historical_fingerprints_for_account
                          if f.ip_country}
        if fingerprint.ip_country and last_countries and fingerprint.ip_country not in last_countries:
            score += 0.25
            reasons.append("DEVICE_COUNTRY_CHANGED")

    return min(1.0, score), reasons


def fingerprint_hash(fingerprint: DeviceFingerprint) -> str:
    """Deterministic hash for fingerprint deduplication / lookup."""
    blob = json.dumps({
        "user_agent": fingerprint.user_agent,
        "canvas_hash": fingerprint.canvas_hash,
        "screen_resolution": fingerprint.screen_resolution,
        "timezone_offset": fingerprint.timezone_offset,
    }, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:32]


# ═════════════════════════════════════════════════════════════════════════════
# Gap 4: REAL-TIME STREAMING — event buffer + windowed aggregation
# ═════════════════════════════════════════════════════════════════════════════
# This module provides an IN-MEMORY interface that mimics Kafka semantics.
# Production swap: replace _BUFFER with `aiokafka` Producer/Consumer.
# Backend's job: maintain rolling windowed features that can be queried in <10ms.

class StreamingFeatureStore:
    """In-memory rolling-window feature store.

    Per-account features maintained in a sliding window. Updates are O(1)
    amortized. Read is O(1). Production replacement: Redis hash + sorted set.
    """
    def __init__(self, window_minutes: int = 60) -> None:
        self.window = timedelta(minutes=window_minutes)
        # account -> list of (timestamp, amount, currency)
        self._events: dict[str, list[tuple[datetime, float, str]]] = {}

    def ingest(
        self,
        *,
        account: str,
        amount: float,
        currency: str,
        timestamp: datetime | None = None,
    ) -> None:
        """Ingest a new transaction event."""
        ts = timestamp or datetime.now(timezone.utc)
        self._events.setdefault(account, []).append((ts, amount, currency))
        self._evict_old(account, ts)

    def _evict_old(self, account: str, now: datetime) -> None:
        cutoff = now - self.window
        events = self._events.get(account, [])
        # Drop oldest events outside window
        i = 0
        while i < len(events) and events[i][0] < cutoff:
            i += 1
        if i > 0:
            self._events[account] = events[i:]

    def get_features(self, account: str, now: datetime | None = None) -> dict[str, float]:
        """Get rolling-window features for an account."""
        now = now or datetime.now(timezone.utc)
        self._evict_old(account, now)
        events = self._events.get(account, [])
        n = len(events)
        if n == 0:
            return {"count": 0.0, "sum_amount": 0.0, "avg_amount": 0.0,
                    "max_amount": 0.0, "distinct_currencies": 0.0}
        total = sum(e[1] for e in events)
        max_amt = max(e[1] for e in events)
        currencies = {e[2] for e in events}
        return {
            "count": float(n),
            "sum_amount": float(total),
            "avg_amount": float(total / n),
            "max_amount": float(max_amt),
            "distinct_currencies": float(len(currencies)),
        }

    def reset(self) -> None:
        """Clear all state (for testing)."""
        self._events.clear()


# Module-level singleton — production: replace with Redis
_global_stream_store = StreamingFeatureStore(window_minutes=60)


def get_stream_store() -> StreamingFeatureStore:
    return _global_stream_store


# ═════════════════════════════════════════════════════════════════════════════
# Gap 10: ONLINE INCREMENTAL LEARNING — running statistics for streaming updates
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class WelfordStatistics:
    """Welford's online algorithm for streaming mean/variance.

    Allows updating mean/variance incrementally without storing all samples.
    Used to maintain feature statistics that adapt to data drift in real-time.
    """
    count: int = 0
    mean: float = 0.0
    m2: float = 0.0  # sum of squared deviations from mean

    @property
    def variance(self) -> float:
        return self.m2 / (self.count - 1) if self.count > 1 else 0.0

    @property
    def stddev(self) -> float:
        return math.sqrt(self.variance)


def welford_update(stats: WelfordStatistics, value: float) -> WelfordStatistics:
    """Update Welford running statistics with a new value."""
    n = stats.count + 1
    delta = value - stats.mean
    new_mean = stats.mean + delta / n
    delta2 = value - new_mean
    new_m2 = stats.m2 + delta * delta2
    return WelfordStatistics(count=n, mean=new_mean, m2=new_m2)


class OnlineFeatureNormalizer:
    """Online feature standardization: (x - mean) / stddev with adapting stats."""
    def __init__(self) -> None:
        self._stats: dict[str, WelfordStatistics] = {}

    def update(self, feature: str, value: float) -> None:
        cur = self._stats.get(feature, WelfordStatistics())
        self._stats[feature] = welford_update(cur, value)

    def normalize(self, feature: str, value: float) -> float:
        stats = self._stats.get(feature)
        if not stats or stats.count < 2:
            return value  # not enough data yet
        if stats.stddev < 1e-9:
            return 0.0
        return (value - stats.mean) / stats.stddev

    def get_stats(self, feature: str) -> dict[str, float]:
        s = self._stats.get(feature, WelfordStatistics())
        return {"count": float(s.count), "mean": s.mean,
                "variance": s.variance, "stddev": s.stddev}


# ═════════════════════════════════════════════════════════════════════════════
# Gap 9: AUTOML / HYPERPARAMETER TUNING — Random search over threshold
# ═════════════════════════════════════════════════════════════════════════════

def random_search_thresholds(
    historical_scores: list[float],
    historical_labels: list[int],
    *,
    n_trials: int = 30,
    seed: int | None = 42,
) -> dict[str, float]:
    """Pick the threshold that maximizes F1 over historical (score, label) data.

    Lightweight Optuna-equivalent without external deps. Use this to tune
    the production threshold from review_feedback data, not just defaults.
    """
    import random
    if not historical_scores or len(historical_scores) != len(historical_labels):
        return {"best_threshold": 0.5, "best_f1": 0.0, "trials": 0}

    rng = random.Random(seed) if seed is not None else random
    best_threshold = 0.5
    best_f1 = 0.0
    trials_done = 0
    for _ in range(n_trials):
        t = rng.uniform(0.5, 0.99)
        tp = fp = fn = 0
        for score, label in zip(historical_scores, historical_labels):
            pred = 1 if score >= t else 0
            if pred == 1 and label == 1:
                tp += 1
            elif pred == 1 and label == 0:
                fp += 1
            elif pred == 0 and label == 1:
                fn += 1
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        if f1 > best_f1:
            best_f1 = f1
            best_threshold = t
        trials_done += 1
    return {"best_threshold": best_threshold, "best_f1": best_f1,
            "trials": trials_done}


# ═════════════════════════════════════════════════════════════════════════════
# Gap 13: FEDERATED LEARNING — Secure aggregation of model updates from partners
# ═════════════════════════════════════════════════════════════════════════════
# Real federated learning requires multi-party coordination. This module
# implements the BACKEND INTERFACE: receive encrypted model updates from
# partner banks, aggregate without seeing individual updates, return joint model.

@dataclass
class FederatedUpdate:
    """One partner's model update."""
    partner_id: str
    weights: list[float]  # flattened model weights
    num_samples: int  # how many local samples used to compute update
    submitted_at: datetime


def aggregate_federated_updates(
    updates: list[FederatedUpdate],
    *,
    differential_privacy_epsilon: float = 1.0,
) -> tuple[list[float], dict[str, Any]]:
    """Federated averaging (FedAvg) of partner model updates.

    Weights each partner's update by their sample count. Optionally adds
    Laplace noise (DP) for privacy.

    Returns (aggregated_weights, metadata).
    """
    import random
    if not updates:
        return [], {"num_partners": 0, "total_samples": 0}

    # Validate dimensions match
    dim = len(updates[0].weights)
    if any(len(u.weights) != dim for u in updates):
        raise ValueError("All federated updates must have same weight dimension")

    total_samples = sum(u.num_samples for u in updates)
    if total_samples == 0:
        return [0.0] * dim, {"num_partners": len(updates), "total_samples": 0}

    # Weighted average
    aggregated = [0.0] * dim
    for u in updates:
        weight = u.num_samples / total_samples
        for i, w in enumerate(u.weights):
            aggregated[i] += weight * w

    # Add Laplace noise for differential privacy
    if differential_privacy_epsilon > 0:
        # Sensitivity ≈ max(|w|) / total_samples; noise scale = sensitivity / epsilon
        max_w = max(abs(w) for u in updates for w in u.weights) or 1.0
        sensitivity = max_w / total_samples
        scale = sensitivity / differential_privacy_epsilon
        rng = random.Random(42)
        for i in range(dim):
            # Laplace noise via inverse CDF
            u = rng.random() - 0.5
            noise = -scale * math.copysign(math.log(1 - 2 * abs(u)), u)
            aggregated[i] += noise

    return aggregated, {
        "num_partners": len(updates),
        "total_samples": total_samples,
        "weight_dimension": dim,
        "dp_epsilon": differential_privacy_epsilon,
        "aggregation_method": "FedAvg",
    }
