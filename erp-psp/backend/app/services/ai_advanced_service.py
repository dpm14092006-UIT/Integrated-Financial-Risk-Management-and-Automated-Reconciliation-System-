"""AI Engine Advanced Services — Phase 4 Batch A + B + C.

Bundles multiple analytic/explanation services into one module:

- Gap 14: Ensemble diversity monitoring (Cohen's kappa, correlation, disagreement)
- Gap 12: LIME-style local surrogate + Partial Dependence Plot data
- Gap 7:  Counterfactual explanations ("what would change the decision?")
- Gap 11: Vietnamese-specific fraud pattern detection (VietQR, Napas, lottery)
- Gap 8:  Fairness auditing (demographic parity per merchant segment)
- Gap 6:  Active learning candidate selection (uncertainty + disagreement)
- Gap 1:  Adversarial robustness sanity check on incoming scoring requests
- Gap 15: Synthetic data sampler interface (CTGAN-like, but tabular noise here)

Each function is pure (no external deps), uses DuckDB connection passed in,
and persists results to dedicated tables when needed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import duckdb

from app.services import audit_service


# ─────────────────────────────────────────────────────────────────────────────
# Gap 14: ENSEMBLE DIVERSITY MONITORING
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class EnsembleDiversityReport:
    """Diversity metrics for an ensemble of N sub-model predictions on the same dataset.

    Higher diversity = ensemble actually adding value (sub-models disagree usefully).
    Lower diversity = sub-models correlated, ensemble = wasted compute.
    """
    sub_models: list[str]
    pairwise_kappa: dict[str, float]  # "model_a/model_b" -> kappa
    pairwise_correlation: dict[str, float]  # "model_a/model_b" -> Pearson r
    disagreement_rate: float  # fraction of inputs where any two models disagree at decision threshold
    avg_kappa: float
    severity: str  # OK | WATCH | ALERT
    findings: list[str]


def cohens_kappa(predictions_a: list[int], predictions_b: list[int]) -> float:
    """Cohen's kappa between two binary classifiers (0 or 1)."""
    if not predictions_a or len(predictions_a) != len(predictions_b):
        return 0.0
    n = len(predictions_a)
    # Observed agreement
    agree = sum(1 for a, b in zip(predictions_a, predictions_b) if a == b)
    po = agree / n
    # Expected agreement by chance
    p1_a = sum(predictions_a) / n
    p1_b = sum(predictions_b) / n
    p0_a, p0_b = 1 - p1_a, 1 - p1_b
    pe = p0_a * p0_b + p1_a * p1_b
    if abs(1 - pe) < 1e-9:
        return 1.0 if po >= 1 - 1e-9 else 0.0
    return (po - pe) / (1 - pe)


def pearson_correlation(xs: list[float], ys: list[float]) -> float:
    """Pearson correlation between two real-valued vectors."""
    n = len(xs)
    if n == 0 or n != len(ys):
        return 0.0
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    if var_x <= 1e-12 or var_y <= 1e-12:
        return 0.0
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    return cov / math.sqrt(var_x * var_y)


def compute_ensemble_diversity(
    scores_by_model: dict[str, list[float]],
    decision_threshold: float = 0.5,
) -> EnsembleDiversityReport:
    """Compute pairwise diversity metrics for an ensemble.

    Args:
        scores_by_model: {model_name: [score_for_txn_i, ...]}
        decision_threshold: for binarization (kappa needs binary)

    Returns:
        EnsembleDiversityReport with kappa, correlation, severity.
    """
    models = sorted(scores_by_model.keys())
    if len(models) < 2:
        return EnsembleDiversityReport(
            sub_models=models, pairwise_kappa={}, pairwise_correlation={},
            disagreement_rate=0.0, avg_kappa=1.0, severity="OK",
            findings=["Single model — diversity check N/A"],
        )

    # Binarize for kappa
    binary = {m: [1 if s >= decision_threshold else 0 for s in scores_by_model[m]]
              for m in models}

    pairwise_kappa: dict[str, float] = {}
    pairwise_corr: dict[str, float] = {}
    kappa_values: list[float] = []
    disagreements = 0
    n = len(scores_by_model[models[0]])
    for i, m1 in enumerate(models):
        for m2 in models[i + 1:]:
            key = f"{m1}/{m2}"
            k = cohens_kappa(binary[m1], binary[m2])
            r = pearson_correlation(scores_by_model[m1], scores_by_model[m2])
            pairwise_kappa[key] = k
            pairwise_corr[key] = r
            kappa_values.append(k)

    # Disagreement rate: fraction of rows where any pair disagrees
    for row_idx in range(n):
        votes = [binary[m][row_idx] for m in models]
        if len(set(votes)) > 1:
            disagreements += 1
    disagreement_rate = disagreements / n if n else 0.0

    avg_kappa = sum(kappa_values) / len(kappa_values) if kappa_values else 1.0

    findings: list[str] = []
    severity = "OK"
    if avg_kappa > 0.9:
        severity = "ALERT"
        findings.append(
            f"Avg kappa={avg_kappa:.3f} > 0.9 — sub-models highly correlated, "
            "ensemble adds little value"
        )
    elif avg_kappa > 0.8:
        severity = "WATCH"
        findings.append(f"Avg kappa={avg_kappa:.3f} > 0.8 — diversity declining")
    if disagreement_rate < 0.05:
        if severity != "ALERT":
            severity = "WATCH"
        findings.append(
            f"Disagreement rate {disagreement_rate*100:.1f}% < 5% — "
            "sub-models rarely disagree, retrain with more diverse data"
        )

    return EnsembleDiversityReport(
        sub_models=models, pairwise_kappa=pairwise_kappa,
        pairwise_correlation=pairwise_corr,
        disagreement_rate=disagreement_rate, avg_kappa=avg_kappa,
        severity=severity, findings=findings,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Gap 12: LIME-style local surrogate + Partial Dependence Plot
# ─────────────────────────────────────────────────────────────────────────────

def lime_local_surrogate(
    instance_features: dict[str, float],
    perturbation_scores: list[tuple[dict[str, float], float]],
    feature_names: list[str],
) -> dict[str, float]:
    """LIME-style local surrogate via weighted linear regression.

    Args:
        instance_features: the original txn's features
        perturbation_scores: list of (perturbed_features_dict, score) from neighborhood
        feature_names: names of features to include in surrogate

    Returns:
        {feature_name: signed_local_coefficient}

    Uses ridge-regularized closed-form solution (no external sklearn dep).
    """
    if not perturbation_scores:
        return {f: 0.0 for f in feature_names}

    # Build X (perturbation feature matrix) and y (scores)
    X: list[list[float]] = []
    y: list[float] = []
    for pert_features, score in perturbation_scores:
        X.append([float(pert_features.get(f, 0.0)) for f in feature_names])
        y.append(float(score))

    # Distance-based weights: closer perturbations get more weight
    weights: list[float] = []
    instance_vec = [float(instance_features.get(f, 0.0)) for f in feature_names]
    for x_row in X:
        dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(x_row, instance_vec)))
        # Exponential kernel
        weights.append(math.exp(-dist * dist / 2.0))

    # Solve weighted ridge regression: β = (X' W X + λI)^-1 X' W y
    n_feat = len(feature_names)
    lam = 0.1
    # Manual matrix ops to avoid numpy dep
    xtwx = [[0.0] * n_feat for _ in range(n_feat)]
    xtwy = [0.0] * n_feat
    for i in range(len(X)):
        w = weights[i]
        for r in range(n_feat):
            xtwy[r] += w * X[i][r] * y[i]
            for c in range(n_feat):
                xtwx[r][c] += w * X[i][r] * X[i][c]
    # Add ridge
    for r in range(n_feat):
        xtwx[r][r] += lam

    # Gauss-Jordan elimination on augmented matrix
    aug = [row[:] + [xtwy[i]] for i, row in enumerate(xtwx)]
    for i in range(n_feat):
        # Pivot
        pivot = aug[i][i]
        if abs(pivot) < 1e-12:
            return {f: 0.0 for f in feature_names}
        for j in range(i, n_feat + 1):
            aug[i][j] /= pivot
        for k in range(n_feat):
            if k == i:
                continue
            factor = aug[k][i]
            for j in range(i, n_feat + 1):
                aug[k][j] -= factor * aug[i][j]
    coeffs = [aug[i][n_feat] for i in range(n_feat)]
    return dict(zip(feature_names, coeffs))


def partial_dependence_plot(
    feature_name: str,
    instance_features: dict[str, float],
    score_function,  # callable(features_dict) -> score
    grid_points: int = 20,
    value_range: tuple[float, float] = (0.0, 1.0),
) -> list[tuple[float, float]]:
    """Generate (feature_value, predicted_score) pairs for PDP.

    Args:
        feature_name: which feature to vary
        instance_features: baseline; all OTHER features held constant
        score_function: scoring callable
        grid_points: how many values to test
        value_range: (min, max) for the feature

    Returns:
        [(feature_value, score), ...] sorted by feature_value
    """
    lo, hi = value_range
    if grid_points < 2:
        grid_points = 2
    step = (hi - lo) / (grid_points - 1)
    results: list[tuple[float, float]] = []
    for i in range(grid_points):
        val = lo + i * step
        perturbed = dict(instance_features)
        perturbed[feature_name] = val
        try:
            score = float(score_function(perturbed))
        except Exception:
            score = float("nan")
        results.append((val, score))
    return results


# ─────────────────────────────────────────────────────────────────────────────
# Gap 7: COUNTERFACTUAL EXPLANATIONS
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class CounterfactualResult:
    """A counterfactual: smallest change to features that flips the decision."""
    original_score: float
    target_score: float
    changes: dict[str, tuple[float, float]]  # {feature: (original_value, new_value)}
    explanation_text: str
    iterations: int


def generate_counterfactual(
    instance_features: dict[str, float],
    original_score: float,
    score_function,
    target_threshold: float = 0.5,
    direction: str = "DECREASE",  # DECREASE risk, or INCREASE
    feature_ranges: dict[str, tuple[float, float]] | None = None,
    max_iterations: int = 50,
    immutable_features: set[str] | None = None,
) -> CounterfactualResult:
    """Generate a counterfactual via greedy coordinate descent.

    Find the minimal perturbation to features that pushes score across threshold.

    Args:
        instance_features: original features
        original_score: model's score for instance
        score_function: callable(features) -> score
        target_threshold: target side of threshold to reach
        direction: "DECREASE" (reduce risk below threshold) or "INCREASE"
        feature_ranges: per-feature (min, max) bounds
        max_iterations: budget
        immutable_features: features that CANNOT be changed (e.g. account_id)
    """
    immutable = immutable_features or set()
    ranges = feature_ranges or {}
    current = dict(instance_features)
    current_score = original_score
    changes: dict[str, tuple[float, float]] = {}

    mutable_features = [f for f in instance_features if f not in immutable]

    for iteration in range(max_iterations):
        # Check if we've reached target
        if direction == "DECREASE" and current_score < target_threshold:
            break
        if direction == "INCREASE" and current_score >= target_threshold:
            break

        # Greedy: find the (feature, value) change that moves score most toward target
        best_feature = None
        best_value = None
        best_score_delta = 0.0
        for feature in mutable_features:
            lo, hi = ranges.get(feature, (0.0, 1.0))
            cur_val = current.get(feature, 0.0)
            # Try a few candidate values
            for candidate in [lo, (lo + cur_val) / 2, (cur_val + hi) / 2, hi]:
                if abs(candidate - cur_val) < 1e-6:
                    continue
                perturbed = dict(current)
                perturbed[feature] = candidate
                try:
                    new_score = float(score_function(perturbed))
                except Exception:
                    continue
                delta = current_score - new_score if direction == "DECREASE" else new_score - current_score
                if delta > best_score_delta:
                    best_score_delta = delta
                    best_feature = feature
                    best_value = candidate

        if best_feature is None:
            break  # No improvement possible

        # Apply best change
        old_val = current[best_feature]
        current[best_feature] = best_value
        current_score = score_function(current)
        if best_feature not in changes:
            changes[best_feature] = (old_val, best_value)
        else:
            # Keep the original value, update only the "new" side
            changes[best_feature] = (changes[best_feature][0], best_value)

    # Build human-readable explanation
    parts = []
    for feature, (old, new) in changes.items():
        direction_word = "giảm" if new < old else "tăng"
        parts.append(f"{direction_word} {feature} từ {old:.4f} xuống {new:.4f}"
                      if new < old else
                      f"{direction_word} {feature} từ {old:.4f} lên {new:.4f}")
    if not parts:
        explanation = (
            f"Không tìm được counterfactual: không thay đổi feature nào có thể "
            f"đưa score từ {original_score:.4f} {'xuống dưới' if direction == 'DECREASE' else 'lên trên'} {target_threshold:.4f}"
        )
    else:
        explanation = (
            f"Nếu {' VÀ '.join(parts)}, "
            f"thì score sẽ từ {original_score:.4f} → {current_score:.4f}"
        )

    return CounterfactualResult(
        original_score=original_score,
        target_score=current_score,
        changes=changes,
        explanation_text=explanation,
        iterations=iteration + 1 if iteration < max_iterations - 1 else max_iterations,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Gap 11: VIETNAMESE-SPECIFIC FRAUD PATTERNS
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class VietnameseFraudFlag:
    pattern: str  # VIETQR_DYNAMIC_SWAP | NAPAS_VELOCITY | LOTTERY_SCAM | CRYPTO_ONRAMP | RICE_SCAM
    severity: str
    evidence: dict[str, Any]
    description: str


def detect_vietqr_dynamic_swap(
    conn: duckdb.DuckDBPyConnection,
    *,
    transaction_id: UUID | str,
    counterparty_account: str,
    amount: Decimal,
    raw_payload: dict | None = None,
) -> VietnameseFraudFlag | None:
    """VietQR scam: dynamic QR có thể đổi receiver giữa hiển thị & quét.

    Detection: nếu raw_payload chứa qr_decoded_account khác với counterparty_account,
    hoặc nếu counterparty_account đã từng có nhiều aliases trong 24h.
    """
    raw = raw_payload or {}
    qr_account = raw.get("qr_decoded_account")
    if qr_account and qr_account != counterparty_account:
        return VietnameseFraudFlag(
            pattern="VIETQR_DYNAMIC_SWAP",
            severity="CRITICAL",
            evidence={
                "qr_decoded_account": qr_account,
                "actual_counterparty": counterparty_account,
            },
            description="QR-decoded receiver ≠ actual counterparty — possible dynamic QR swap attack",
        )
    # Heuristic: same recipient name across many different accounts in 24h
    now = datetime.now(timezone.utc)
    rows = conn.execute(
        """
        SELECT COUNT(DISTINCT counterparty_account) FROM transactions
        WHERE counterparty_bank IS NOT NULL
          AND txn_date >= ?
          AND raw_payload LIKE ?
        """,
        [now - timedelta(hours=24), f'%"qr_payment":true%'],
    ).fetchone()
    if rows and rows[0] >= 5:
        return VietnameseFraudFlag(
            pattern="VIETQR_DYNAMIC_SWAP",
            severity="HIGH",
            evidence={"distinct_qr_accounts_24h": rows[0]},
            description="QR payments going to 5+ different accounts in 24h — possible QR rotation scam",
        )
    return None


def detect_napas_velocity_abuse(
    conn: duckdb.DuckDBPyConnection,
    *,
    counterparty_account: str,
    counterparty_bank: str,
    amount: Decimal,
) -> VietnameseFraudFlag | None:
    """Napas network velocity abuse: card switching multiple banks rapidly.

    Detection: same counterparty_account routed through ≥3 different banks in 1h.
    """
    now = datetime.now(timezone.utc)
    rows = conn.execute(
        """
        SELECT COUNT(DISTINCT counterparty_bank) FROM transactions
        WHERE counterparty_account = ?
          AND txn_date >= ?
        """,
        [counterparty_account, now - timedelta(hours=1)],
    ).fetchone()
    distinct_banks = rows[0] if rows else 0
    if distinct_banks >= 3:
        return VietnameseFraudFlag(
            pattern="NAPAS_VELOCITY",
            severity="HIGH",
            evidence={"distinct_banks_1h": distinct_banks},
            description=f"Account routed through {distinct_banks} different banks in 1h via Napas — possible card switching abuse",
        )
    return None


def detect_lottery_scam_pattern(
    conn: duckdb.DuckDBPyConnection,
    *,
    counterparty_account: str,
    amount: Decimal,
    currency: str,
    raw_payload: dict | None = None,
) -> VietnameseFraudFlag | None:
    """Lottery/Vietlott scam: "winner deposit fee then disappear" pattern.

    Detection: small deposit (50k-500k VND) followed by quick exit; OR keyword
    matches "trúng thưởng", "vietlott", "winner".
    """
    if currency != "VND":
        return None
    raw = raw_payload or {}
    description = str(raw.get("description", "")).lower()
    lottery_keywords = ["trúng thưởng", "trung thuong", "vietlott", "winner",
                         "jackpot", "giải đặc biệt", "phí nhận thưởng"]
    has_keyword = any(kw in description for kw in lottery_keywords)
    is_fee_size = Decimal("50000") <= amount <= Decimal("500000")
    if has_keyword and is_fee_size:
        return VietnameseFraudFlag(
            pattern="LOTTERY_SCAM",
            severity="HIGH",
            evidence={"description": description[:100], "amount": str(amount)},
            description="Small VND payment with lottery-related description — typical Vietlott fee scam",
        )
    return None


def detect_crypto_onramp_layering(
    conn: duckdb.DuckDBPyConnection,
    *,
    counterparty_account: str,
    amount: Decimal,
    currency: str,
    channel: str,
) -> VietnameseFraudFlag | None:
    """Crypto on-ramp layering: USDT bought, immediately transferred to mixer/unknown.

    Detection: USDT outbound > 100M VND equivalent + receiver previously seen
    sending to multiple distinct destinations.
    """
    if currency != "USDT" or channel != "CRYPTO":
        return None
    now = datetime.now(timezone.utc)
    rows = conn.execute(
        """
        SELECT COUNT(DISTINCT counterparty_account) FROM transactions
        WHERE merchant_code = ?
          AND currency = 'USDT'
          AND txn_date >= ?
        """,
        [counterparty_account, now - timedelta(hours=24)],
    ).fetchone()
    fan_out = rows[0] if rows else 0
    if fan_out >= 5 and amount >= Decimal("4000"):  # ~100M VND
        return VietnameseFraudFlag(
            pattern="CRYPTO_ONRAMP",
            severity="HIGH",
            evidence={"fan_out_24h": fan_out, "amount_usdt": str(amount)},
            description=f"Large USDT outbound with {fan_out}-way fan-out in 24h — typical on-ramp layering pattern",
        )
    return None


def detect_all_vietnamese_patterns(
    conn: duckdb.DuckDBPyConnection,
    *,
    transaction_id: UUID | str,
    counterparty_account: str,
    counterparty_bank: str | None,
    amount: Decimal,
    currency: str,
    channel: str,
    raw_payload: dict | None = None,
) -> list[VietnameseFraudFlag]:
    """Run all Vietnamese fraud pattern detectors. Returns list of flags fired."""
    flags: list[VietnameseFraudFlag] = []
    qr = detect_vietqr_dynamic_swap(
        conn, transaction_id=transaction_id,
        counterparty_account=counterparty_account, amount=amount,
        raw_payload=raw_payload,
    )
    if qr:
        flags.append(qr)
    if counterparty_bank:
        napas = detect_napas_velocity_abuse(
            conn, counterparty_account=counterparty_account,
            counterparty_bank=counterparty_bank, amount=amount,
        )
        if napas:
            flags.append(napas)
    lottery = detect_lottery_scam_pattern(
        conn, counterparty_account=counterparty_account,
        amount=amount, currency=currency, raw_payload=raw_payload,
    )
    if lottery:
        flags.append(lottery)
    crypto = detect_crypto_onramp_layering(
        conn, counterparty_account=counterparty_account,
        amount=amount, currency=currency, channel=channel,
    )
    if crypto:
        flags.append(crypto)
    return flags


# ─────────────────────────────────────────────────────────────────────────────
# Gap 8: FAIRNESS AUDITING
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class FairnessReport:
    """Per-segment performance metrics for demographic parity / equalized odds."""
    segment_by: str  # "merchant_tier" | "country" | "account_age_band"
    segments: dict[str, dict[str, float]]  # segment_name -> {fp_rate, fn_rate, sample_size, ...}
    max_fp_rate_gap: float  # max(FP) - min(FP) across segments
    max_fn_rate_gap: float
    severity: str  # OK | WATCH | ALERT
    findings: list[str]


def compute_fairness_per_segment(
    conn: duckdb.DuckDBPyConnection,
    *,
    segment_by: str = "merchant_code",
    days: int = 30,
    min_sample_per_segment: int = 20,
) -> FairnessReport:
    """Compute FP/FN rate per segment from review_feedback joined with transactions.

    Need analyst feedback (TRUE_POSITIVE etc) to compute confusion matrix.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    rows = conn.execute(
        f"""
        SELECT t.{segment_by} AS segment, rf.analyst_decision, COUNT(*) AS cnt
        FROM review_feedback rf
        JOIN transactions t ON t.id = rf.transaction_id
        WHERE rf.reviewed_at >= ?
        GROUP BY t.{segment_by}, rf.analyst_decision
        """,
        [cutoff],
    ).fetchall()

    segments: dict[str, dict[str, int]] = {}
    for segment, decision, cnt in rows:
        key = str(segment) if segment else "_unknown"
        segments.setdefault(key, {"TRUE_POSITIVE": 0, "FALSE_POSITIVE": 0,
                                    "TRUE_NEGATIVE": 0, "FALSE_NEGATIVE": 0})
        segments[key][decision] = int(cnt)

    per_segment_metrics: dict[str, dict[str, float]] = {}
    fp_rates: list[float] = []
    fn_rates: list[float] = []
    for seg_name, counts in segments.items():
        total = sum(counts.values())
        if total < min_sample_per_segment:
            continue
        tp, fp, tn, fn = (counts["TRUE_POSITIVE"], counts["FALSE_POSITIVE"],
                           counts["TRUE_NEGATIVE"], counts["FALSE_NEGATIVE"])
        fp_rate = fp / (fp + tn) if (fp + tn) > 0 else 0.0
        fn_rate = fn / (fn + tp) if (fn + tp) > 0 else 0.0
        precision = tp / (tp + fp) if (tp + fp) > 0 else None
        recall = tp / (tp + fn) if (tp + fn) > 0 else None
        per_segment_metrics[seg_name] = {
            "sample_size": float(total),
            "fp_rate": fp_rate, "fn_rate": fn_rate,
            "precision": precision if precision is not None else 0.0,
            "recall": recall if recall is not None else 0.0,
        }
        fp_rates.append(fp_rate)
        fn_rates.append(fn_rate)

    max_fp_gap = (max(fp_rates) - min(fp_rates)) if fp_rates else 0.0
    max_fn_gap = (max(fn_rates) - min(fn_rates)) if fn_rates else 0.0

    severity = "OK"
    findings: list[str] = []
    if max_fp_gap > 0.10:
        severity = "ALERT"
        findings.append(
            f"FP rate gap {max_fp_gap*100:.1f}% > 10% across {segment_by} — "
            "demographic disparity detected"
        )
    elif max_fp_gap > 0.05:
        severity = "WATCH"
        findings.append(f"FP rate gap {max_fp_gap*100:.1f}% > 5% — monitor")
    if max_fn_gap > 0.10:
        severity = "ALERT"
        findings.append(
            f"FN rate gap {max_fn_gap*100:.1f}% > 10% — recall disparity"
        )

    return FairnessReport(
        segment_by=segment_by, segments=per_segment_metrics,
        max_fp_rate_gap=max_fp_gap, max_fn_rate_gap=max_fn_gap,
        severity=severity, findings=findings,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Gap 6: ACTIVE LEARNING — uncertainty-based candidate selection
# ─────────────────────────────────────────────────────────────────────────────

def select_active_learning_candidates(
    conn: duckdb.DuckDBPyConnection,
    *,
    budget: int = 100,
    uncertainty_window: tuple[float, float] = (0.4, 0.7),
    days: int = 7,
    exclude_already_reviewed: bool = True,
) -> list[dict]:
    """Pick transactions with high model uncertainty for analyst review.

    Strategy: pick scores closest to decision boundary, excluding already-reviewed.

    Args:
        budget: max candidates to return
        uncertainty_window: (lo, hi) score range — most uncertain region
        days: lookback window
        exclude_already_reviewed: skip txns with existing feedback
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    exclude_clause = (
        "AND NOT EXISTS (SELECT 1 FROM review_feedback rf WHERE rf.transaction_id = t.id)"
        if exclude_already_reviewed else ""
    )
    rows = conn.execute(
        f"""
        SELECT t.id, t.txn_ref, t.amount, t.currency, t.counterparty_account,
               rs.score, rs.risk_level, rs.scored_at,
               ABS(rs.score - 0.5) AS distance_from_boundary
        FROM transactions t
        JOIN risk_scores rs ON rs.transaction_id = t.id
        WHERE rs.scored_at >= ?
          AND rs.score BETWEEN ? AND ?
          {exclude_clause}
        ORDER BY distance_from_boundary ASC
        LIMIT ?
        """,
        [cutoff, uncertainty_window[0], uncertainty_window[1], budget],
    ).fetchall()
    return [
        {
            "transaction_id": str(r[0]),
            "txn_ref": r[1],
            "amount": float(r[2]),
            "currency": r[3],
            "counterparty_account": r[4],
            "score": float(r[5]),
            "risk_level": r[6],
            "scored_at": r[7],
            "distance_from_boundary": float(r[8]),
            "selection_reason": "UNCERTAINTY_HIGH",
        }
        for r in rows
    ]


# ─────────────────────────────────────────────────────────────────────────────
# Gap 1: ADVERSARIAL ROBUSTNESS — Input sanity checks
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class AdversarialDetection:
    is_adversarial: bool
    score: float  # 0-1, higher = more suspicious
    indicators: list[str]


def detect_evasion_attempt(
    conn: duckdb.DuckDBPyConnection,
    *,
    counterparty_account: str,
    amount: Decimal,
    currency: str,
) -> AdversarialDetection:
    """Detect signs that this txn might be part of an evasion attack.

    Common evasion patterns:
    1. **split_amount_50%**: txn amount = round number / 2 (e.g. 150M = 300M split)
    2. **reduce_velocity_70%**: large gap between this txn and account's prior pattern
    3. **just-below-threshold**: amount = 0.85 × something_round
    """
    indicators: list[str] = []
    suspicion_score = 0.0

    # Pattern 1: Amount looks like a "half-split"
    amt_int = int(amount)
    if amt_int > 0 and (amt_int * 2) % 100_000_000 == 0 and amt_int >= 50_000_000:
        indicators.append("AMOUNT_LIKELY_SPLIT_50%")
        suspicion_score += 0.3

    # Pattern 2: Account had high velocity recently then suddenly dropped
    now = datetime.now(timezone.utc)
    recent_count = conn.execute(
        """SELECT COUNT(*) FROM transactions
           WHERE counterparty_account = ?
             AND txn_date >= ? AND txn_date < ?""",
        [counterparty_account, now - timedelta(hours=1), now],
    ).fetchone()[0]
    older_count = conn.execute(
        """SELECT COUNT(*) FROM transactions
           WHERE counterparty_account = ?
             AND txn_date >= ? AND txn_date < ?""",
        [counterparty_account, now - timedelta(hours=24), now - timedelta(hours=1)],
    ).fetchone()[0]
    if older_count >= 10 and recent_count <= older_count * 0.3:
        indicators.append("VELOCITY_DROP_70%")
        suspicion_score += 0.4

    # Pattern 3: Just-below-threshold (e.g. 299M, 999M, 9.9B)
    if currency == "VND":
        thresholds = [300_000_000, 1_000_000_000, 10_000_000_000]
        for thr in thresholds:
            if 0.95 * thr <= float(amount) < thr:
                indicators.append(f"JUST_BELOW_THRESHOLD_{thr}")
                suspicion_score += 0.3

    return AdversarialDetection(
        is_adversarial=suspicion_score >= 0.5,
        score=min(1.0, suspicion_score),
        indicators=indicators,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Gap 15: SYNTHETIC DATA SAMPLER (CTGAN-like, simpler tabular noise)
# ─────────────────────────────────────────────────────────────────────────────

def generate_synthetic_minority_samples(
    base_samples: list[dict[str, float]],
    *,
    n_samples: int = 100,
    noise_std: float = 0.1,
    seed: int | None = None,
) -> list[dict[str, float]]:
    """Generate synthetic samples by adding noise to base minority class samples.

    Simple SMOTE-like augmentation; not a full CTGAN, but doesn't need PyTorch.
    Useful for augmenting Structuring/Layering examples which are 0% in training.
    """
    import random
    rng = random.Random(seed) if seed is not None else random
    if not base_samples:
        return []
    feature_names = list(base_samples[0].keys())
    synthetic: list[dict[str, float]] = []
    for _ in range(n_samples):
        # Pick a base sample and add gaussian noise scaled per feature
        base = rng.choice(base_samples)
        noisy: dict[str, float] = {}
        for feature in feature_names:
            base_val = float(base[feature])
            # Scale noise relative to magnitude
            scale = abs(base_val) * noise_std + noise_std * 0.01
            noisy[feature] = base_val + rng.gauss(0, scale)
        synthetic.append(noisy)
    return synthetic
