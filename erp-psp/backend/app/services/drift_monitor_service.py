"""Online drift monitoring service.

Monitors:
- **Score distribution PSI** (Population Stability Index): so sánh phân phối
  risk_score trong cửa sổ gần đây vs. baseline training. PSI > 0.25 → severe drift.
- **Score level shifts**: tỷ lệ CRITICAL/HIGH/MEDIUM/LOW thay đổi đột ngột.
- **Fallback rate**: nếu >30% scoring fallback → ML engine có vấn đề.

Caller có thể gọi `hourly_drift_check()` từ cron/scheduled job.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import duckdb


@dataclass
class DriftReport:
    psi: float
    score_level_distribution: dict[str, float]
    fallback_rate: float
    sample_size: int
    window_start: datetime
    window_end: datetime
    severity: str  # OK | WATCH | ALERT
    findings: list[str] = field(default_factory=list)


# Baseline distribution from training data (V4 20M model card).
# Approx fractions: ~85% LOW, ~10% MEDIUM, ~4% HIGH, ~1% CRITICAL
BASELINE_DISTRIBUTION: dict[str, float] = {
    "LOW": 0.85,
    "MEDIUM": 0.10,
    "HIGH": 0.04,
    "CRITICAL": 0.01,
}


def _classify_level(score: float) -> str:
    if score >= 0.99:
        return "CRITICAL"
    if score >= 0.95:
        return "HIGH"
    if score >= 0.85:
        return "MEDIUM"
    return "LOW"


def compute_psi(actual_dist: dict[str, float], expected_dist: dict[str, float]) -> float:
    """Population Stability Index.

    PSI = Σ (actual_i - expected_i) × ln(actual_i / expected_i)

    Interpretation:
    - PSI < 0.10  → No significant drift
    - 0.10-0.25   → Some drift, monitor
    - PSI > 0.25  → Severe drift, recommend retrain
    """
    psi = 0.0
    eps = 1e-6
    for bucket, expected in expected_dist.items():
        actual = actual_dist.get(bucket, 0.0)
        a = max(actual, eps)
        e = max(expected, eps)
        psi += (a - e) * math.log(a / e)
    return psi


def compute_actual_distribution(
    conn: duckdb.DuckDBPyConnection,
    *,
    window_hours: int = 1,
) -> tuple[dict[str, float], int, float]:
    """Compute actual score level distribution in last window_hours.
    Returns (distribution, sample_size, fallback_rate).
    """
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=window_hours)
    rows = conn.execute(
        """
        SELECT score, is_fallback FROM risk_scores
        WHERE scored_at >= ?
        """,
        [cutoff],
    ).fetchall()

    if not rows:
        return {"LOW": 0.0, "MEDIUM": 0.0, "HIGH": 0.0, "CRITICAL": 0.0}, 0, 0.0

    counts = {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "CRITICAL": 0}
    fallback_count = 0
    for score, is_fallback in rows:
        if score is None:
            continue
        counts[_classify_level(float(score))] += 1
        if is_fallback:
            fallback_count += 1

    total = sum(counts.values())
    if total == 0:
        return {k: 0.0 for k in counts}, 0, 0.0
    distribution = {k: v / total for k, v in counts.items()}
    fallback_rate = fallback_count / total
    return distribution, total, fallback_rate


def hourly_drift_check(
    conn: duckdb.DuckDBPyConnection,
    *,
    window_hours: int = 1,
    min_sample_size: int = 30,
    psi_warn_threshold: float = 0.10,
    psi_alert_threshold: float = 0.25,
    fallback_alert_rate: float = 0.30,
) -> DriftReport:
    """Run drift check over last window_hours, return DriftReport with severity."""
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(hours=window_hours)

    actual_dist, sample_size, fallback_rate = compute_actual_distribution(
        conn, window_hours=window_hours
    )

    findings: list[str] = []
    severity = "OK"

    if sample_size < min_sample_size:
        return DriftReport(
            psi=0.0, score_level_distribution=actual_dist,
            fallback_rate=fallback_rate, sample_size=sample_size,
            window_start=window_start, window_end=now, severity="OK",
            findings=[f"Sample too small ({sample_size} < {min_sample_size}), skipping PSI"],
        )

    psi = compute_psi(actual_dist, BASELINE_DISTRIBUTION)

    if psi >= psi_alert_threshold:
        severity = "ALERT"
        findings.append(f"PSI={psi:.3f} ≥ {psi_alert_threshold} (severe drift)")
    elif psi >= psi_warn_threshold:
        severity = "WATCH"
        findings.append(f"PSI={psi:.3f} ≥ {psi_warn_threshold} (mild drift)")

    if fallback_rate >= fallback_alert_rate:
        severity = "ALERT"
        findings.append(
            f"Fallback rate {fallback_rate*100:.1f}% ≥ {fallback_alert_rate*100:.0f}%"
            " — ML engine may be unhealthy"
        )

    # Specific shifts: CRITICAL rate
    crit_baseline = BASELINE_DISTRIBUTION["CRITICAL"]
    crit_actual = actual_dist.get("CRITICAL", 0.0)
    if crit_actual >= crit_baseline * 3:  # 3x baseline
        if severity != "ALERT":
            severity = "WATCH"
        findings.append(
            f"CRITICAL rate {crit_actual*100:.2f}% is ≥3x baseline {crit_baseline*100:.2f}%"
        )

    return DriftReport(
        psi=psi,
        score_level_distribution=actual_dist,
        fallback_rate=fallback_rate,
        sample_size=sample_size,
        window_start=window_start,
        window_end=now,
        severity=severity,
        findings=findings,
    )


def store_drift_report(
    conn: duckdb.DuckDBPyConnection,
    report: DriftReport,
) -> None:
    """Persist drift report to drift_monitoring_runs table."""
    from uuid import uuid4
    import json
    conn.execute(
        """
        INSERT INTO drift_monitoring_runs (
            id, window_start, window_end, psi, severity,
            sample_size, fallback_rate, distribution_json, findings_json,
            created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            str(uuid4()), report.window_start, report.window_end,
            report.psi, report.severity, report.sample_size,
            report.fallback_rate,
            json.dumps(report.score_level_distribution),
            json.dumps(report.findings),
            datetime.now(timezone.utc),
        ],
    )
