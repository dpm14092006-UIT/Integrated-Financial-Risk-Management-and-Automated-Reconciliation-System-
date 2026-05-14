"""
validate_v4_20m.py  ─  P0 Production Validation for V4-20M
=============================================================
Runs ALL P0 mandatory checks before production deployment:
  1. Error analysis (TP/FP/FN/TN) at transaction level
  2. Confusion matrix + PR-AUC + Average Precision + Precision@K + Recall@K
  3. FN analysis by inferred typology (Smurfing/Structuring/Layering/Round-trip/Fan-out)
  4. FP analysis by inferred legit cluster
  5. Confident wrong cases (high-score FP, low-score FN, near-threshold, extreme)
  6. Multi-tier threshold strategy (Critical/High/Medium/Low)
  7. Alert volume + precision/recall per tier
  8. Cost-sensitive threshold optimization
  9. Out-of-time validation (train/val/test chronological splits — already chronological)
 10. Saves JSON report to models/20m/validation_report.json

Usage:
  cd erp-psp
  .venv/bin/python ai-engine/scripts/validate_v4_20m.py
  .venv/bin/python ai-engine/scripts/validate_v4_20m.py --sample 300000  # faster run
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

MODELS_DIR = ROOT / "models" / "20m"
DATA_DIR   = ROOT / "data"  / "20m"
REPORT_DIR = ROOT / "reports" / "20m"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

NUMERIC_FEATURES = [
    "amount_log_norm", "is_round_number", "high_risk_channel", "currency_risk",
    "is_cross_border", "has_fx_conversion", "fx_diff_ratio", "is_high_value",
    "sender_activity", "sender_avg_log", "sender_zscore", "receiver_activity",
    "bank_pair_freq", "txn_count_1h", "txn_count_24h", "fan_out_ratio",
    "circular_flag", "amount_percentile_bank",
]

# ── Multi-tier thresholds ──────────────────────────────────────────────────────
TIERS = {
    "CRITICAL": {"min": 0.99, "max": 1.01, "action": "Auto-block / hold + review ngay",   "sla": "Ngay lập tức"},
    "HIGH":     {"min": 0.95, "max": 0.99, "action": "Manual review",                      "sla": "Trong 4h"},
    "MEDIUM":   {"min": 0.85, "max": 0.95, "action": "Secondary queue",                    "sla": "Trong 24h"},
    "LOW":      {"min": 0.00, "max": 0.85, "action": "Pass / spot-check",                 "sla": "N/A"},
}

# ── Cost assumptions (USD) ─────────────────────────────────────────────────────
COST_FN       = 15_000   # avg fraud loss + regulatory fine
COST_FP       = 50       # review cost + customer friction
COST_REVIEW   = 20       # analyst time per alert
TXN_PER_DAY   = 100_000  # estimated daily production volume


# ══════════════════════════════════════════════════════════════════════════════
# 1.  LOAD MODELS & DATA
# ══════════════════════════════════════════════════════════════════════════════

def load_models():
    import joblib
    from catboost import CatBoostClassifier

    print("Loading V4-20M models from", MODELS_DIR)
    et    = joblib.load(MODELS_DIR / "extra_trees_model.joblib")
    cb    = CatBoostClassifier(); cb.load_model(str(MODELS_DIR / "catboost_model.cbm"))
    hg    = joblib.load(MODELS_DIR / "histgb_model.joblib")
    ano   = joblib.load(MODELS_DIR / "anomaly_detector.joblib")
    meta_bundle = joblib.load(MODELS_DIR / "meta_model.joblib")
    manifest    = json.loads((MODELS_DIR / "manifest.json").read_text())
    print(f"  manifest: version={manifest['model_version']}  AUC={manifest['auc_roc']}  threshold={manifest['best_threshold']}")
    return et, cb, hg, ano, meta_bundle, manifest


def load_split(name: str, sample: int | None = None):
    import polars as pl
    path = DATA_DIR / f"{name}.parquet"
    df = pl.read_parquet(path)
    if sample and sample < len(df):
        df = df.sample(n=sample, seed=42)
    X = df.select(NUMERIC_FEATURES).to_numpy().astype(np.float32)
    X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)
    y = df["is_laundering"].to_numpy().astype(np.int8)
    print(f"  {name}: {X.shape}  fraud={y.mean():.3%}")
    return X, y, df


def score_with_ensemble(et, cb, hg, ano, meta_bundle, X):
    meta = meta_bundle["meta"]
    scaler = meta_bundle["scaler"]

    feats = []
    feats.append(et.predict_proba(X)[:, 1])
    feats.append(cb.predict_proba(X)[:, 1])
    feats.append(hg.predict_proba(X)[:, 1])
    ano_raw = -ano.decision_function(X)
    ano_norm = (ano_raw - ano_raw.min()) / (np.ptp(ano_raw) + 1e-9)
    feats.append(ano_norm)

    X_meta = np.column_stack(feats)
    X_meta_s = scaler.transform(X_meta)
    scores = meta.predict_proba(X_meta_s)[:, 1]
    return scores, np.column_stack(feats)  # (N,), (N,4)


# ══════════════════════════════════════════════════════════════════════════════
# 2.  METRICS
# ══════════════════════════════════════════════════════════════════════════════

def compute_all_metrics(y_true, y_score, threshold: float):
    from sklearn.metrics import (
        average_precision_score, confusion_matrix, f1_score,
        precision_recall_curve, precision_score, recall_score, roc_auc_score,
    )

    y_pred = (y_score >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred).ravel()

    roc_auc   = roc_auc_score(y_true, y_score)
    pr_auc    = average_precision_score(y_true, y_score)
    precision = precision_score(y_true, y_pred, zero_division=0)
    recall    = recall_score(y_true, y_pred, zero_division=0)
    f1        = f1_score(y_true, y_pred, zero_division=0)
    specificity = tn / (tn + fp + 1e-9)

    # Precision@K / Recall@K  (top-K alerts by score)
    n_fraud = int(y_true.sum())
    sorted_idx = np.argsort(y_score)[::-1]
    p_at_k, r_at_k = {}, {}
    for K in [100, 500, 1000, 5000, 10000]:
        if K > len(y_true):
            continue
        topk = y_true[sorted_idx[:K]]
        p_at_k[K] = float(topk.mean())
        r_at_k[K] = float(topk.sum() / n_fraud)

    # PR curve
    precs, recs, thresh_pr = precision_recall_curve(y_true, y_score)

    return {
        "roc_auc": round(float(roc_auc), 4),
        "pr_auc": round(float(pr_auc), 4),
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "f1": round(float(f1), 4),
        "specificity": round(float(specificity), 4),
        "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn),
        "alert_volume": int(tp + fp),
        "alert_rate": round(float((tp + fp) / len(y_true)), 4),
        "precision_at_k": {str(k): round(v, 4) for k, v in p_at_k.items()},
        "recall_at_k":    {str(k): round(v, 4) for k, v in r_at_k.items()},
        "threshold_used": round(float(threshold), 4),
        "n_total": int(len(y_true)),
        "n_fraud": int(n_fraud),
        "n_legit": int(len(y_true) - n_fraud),
    }


# ══════════════════════════════════════════════════════════════════════════════
# 3.  TYPOLOGY INFERENCE (từ features)
# ══════════════════════════════════════════════════════════════════════════════

def infer_typology(df_polars):
    """
    Infer fraud typology from features — không có ground truth label nên dùng
    rule-based heuristics dựa trên domain knowledge.
    Returns: np.ndarray of shape (N,) with string labels.
    """
    import polars as pl

    df = df_polars.with_columns([
        # Round-tripping: circular path detected
        pl.when(pl.col("circular_flag") == 1).then(pl.lit("Round-tripping"))
        # Smurfing: nhiều giao dịch nhỏ trong 1h
        .when((pl.col("txn_count_1h") >= 5) & (pl.col("amount_log_norm") < 0.25)).then(pl.lit("Smurfing"))
        # Structuring: round number + nhiều txn trong ngày
        .when((pl.col("is_round_number") == 1) & (pl.col("txn_count_24h") >= 4)).then(pl.lit("Structuring"))
        # Fan-in/Fan-out: high fan-out ratio
        .when((pl.col("fan_out_ratio") >= 0.7) & (pl.col("txn_count_24h") >= 6)).then(pl.lit("Fan-in/Fan-out"))
        # Layering: cross-border + FX conversion
        .when((pl.col("is_cross_border") == 1) & (pl.col("has_fx_conversion") == 1)).then(pl.lit("Layering"))
        .otherwise(pl.lit("Unclassified")).alias("typology")
    ])
    return df["typology"].to_numpy()


def infer_legit_cluster(df_polars):
    """
    Infer legit cluster from features for FP analysis.
    """
    import polars as pl

    df = df_polars.with_columns([
        pl.when((pl.col("sender_activity") > 3.0) & (pl.col("amount_log_norm") < 0.4))
            .then(pl.lit("High-volume merchant"))
        .when((pl.col("is_round_number") == 1) & (pl.col("txn_count_24h") >= 3) & (pl.col("sender_zscore").abs() < 1.5))
            .then(pl.lit("Payroll/payout"))
        .when((pl.col("amount_log_norm") > 0.8) & (pl.col("is_cross_border") == 0))
            .then(pl.lit("High-value legit transfer"))
        .when((pl.col("sender_activity") < 0.5))
            .then(pl.lit("New account legit"))
        .when((pl.col("bank_pair_freq") > 0.01) & (pl.col("txn_count_24h") >= 5) & (pl.col("sender_zscore").abs() < 1.0))
            .then(pl.lit("Giao dịch theo chu kỳ"))
        .when((pl.col("sender_activity") > 2.0) & (pl.col("sender_zscore").abs() < 2.0))
            .then(pl.lit("Người dùng thường xuyên chuyển tiền"))
        .otherwise(pl.lit("Other legit"))
        .alias("legit_cluster")
    ])
    return df["legit_cluster"].to_numpy()


# ══════════════════════════════════════════════════════════════════════════════
# 4.  ERROR ANALYSIS
# ══════════════════════════════════════════════════════════════════════════════

def error_analysis(y_true, y_score, df_polars, threshold: float):
    print("\n── Error Analysis ──────────────────────────────────────────────")
    y_pred = (y_score >= threshold).astype(int)

    mask_tp = (y_true == 1) & (y_pred == 1)
    mask_fn = (y_true == 1) & (y_pred == 0)
    mask_fp = (y_true == 0) & (y_pred == 1)
    mask_tn = (y_true == 0) & (y_pred == 0)

    print(f"  TP={mask_tp.sum():>8,}  FP={mask_fp.sum():>8,}")
    print(f"  FN={mask_fn.sum():>8,}  TN={mask_tn.sum():>8,}")

    typologies    = infer_typology(df_polars)
    legit_clusters = infer_legit_cluster(df_polars)

    # ── Table 1: FN by typology ───────────────────────────────────────────
    fn_by_typology = {}
    all_fraud_mask = (y_true == 1)
    for typo in ["Smurfing", "Layering", "Structuring", "Round-tripping", "Fan-in/Fan-out", "Unclassified"]:
        typo_mask = (typologies == typo)
        n_fraud_typo = int((all_fraud_mask & typo_mask).sum())
        n_fn_typo    = int((mask_fn & typo_mask).sum())
        fn_rate      = round(n_fn_typo / n_fraud_typo, 4) if n_fraud_typo > 0 else None
        fn_by_typology[typo] = {
            "n_fraud_total": n_fraud_typo,
            "n_fn":          n_fn_typo,
            "fn_rate":       fn_rate,
            "nhận_xét": _fn_comment(typo, fn_rate),
        }
        print(f"  [FN Typology] {typo:<22} fraud={n_fraud_typo:>6,}  fn={n_fn_typo:>5,}  rate={fn_rate}")

    # ── Table 2: FP by legit cluster ─────────────────────────────────────
    fp_by_cluster = {}
    total_fp = int(mask_fp.sum())
    for cluster in [
        "High-volume merchant", "Payroll/payout", "High-value legit transfer",
        "New account legit", "Giao dịch theo chu kỳ", "Người dùng thường xuyên chuyển tiền", "Other legit"
    ]:
        cl_mask = (legit_clusters == cluster)
        n_fp_cl = int((mask_fp & cl_mask).sum())
        pct     = round(n_fp_cl / total_fp, 4) if total_fp > 0 else 0.0
        fp_by_cluster[cluster] = {
            "n_fp":          n_fp_cl,
            "pct_of_total_fp": pct,
            "nguyên_nhân": _fp_reason(cluster),
        }
        print(f"  [FP Cluster] {cluster:<38} n={n_fp_cl:>6,}  pct={pct:.1%}")

    # ── Table 3: Confident wrong cases ───────────────────────────────────
    confident_wrong = {
        "high_score_fp": {
            "desc": "y_true=legit, score>0.99 (false alarm cực kỳ mạnh)",
            "count": int(((y_true == 0) & (y_score > 0.99)).sum()),
            "sample_scores": sorted(y_score[(y_true == 0) & (y_score > 0.99)].tolist(), reverse=True)[:10],
        },
        "low_score_fn": {
            "desc": "y_true=fraud, score<0.50 (model bỏ qua hoàn toàn)",
            "count": int(((y_true == 1) & (y_score < 0.50)).sum()),
            "sample_scores": sorted(y_score[(y_true == 1) & (y_score < 0.50)].tolist())[:10],
        },
        "near_threshold": {
            "desc": f"score trong [{threshold-0.02:.3f}, {threshold+0.02:.3f}] — dễ flip",
            "count": int(((y_score >= threshold - 0.02) & (y_score <= threshold + 0.02)).sum()),
            "fraud_in_band": int(((y_true == 1) & (y_score >= threshold - 0.02) & (y_score <= threshold + 0.02)).sum()),
        },
        "extreme_error_fp": {
            "desc": "score>0.98 nhưng legit",
            "count": int(((y_true == 0) & (y_score > 0.98)).sum()),
        },
        "extreme_error_fn": {
            "desc": "score<0.30 nhưng fraud",
            "count": int(((y_true == 1) & (y_score < 0.30)).sum()),
        },
    }
    for key, val in confident_wrong.items():
        print(f"  [Wrong] {key:<22} count={val['count']:>6,}  — {val['desc']}")

    return {
        "tp": int(mask_tp.sum()),
        "fp": int(mask_fp.sum()),
        "fn": int(mask_fn.sum()),
        "tn": int(mask_tn.sum()),
        "fn_by_typology": fn_by_typology,
        "fp_by_legit_cluster": fp_by_cluster,
        "confident_wrong_cases": confident_wrong,
    }


def _fn_comment(typo: str, rate) -> str:
    if rate is None:
        return "Không có dữ liệu"
    comments = {
        "Smurfing":       "Nhiều txn nhỏ — velocity features có thể chưa đủ mạnh",
        "Layering":       "Cross-border + FX — model nhận biết tốt nhưng cần thêm country-risk",
        "Structuring":    "Round-number detection tốt, nhưng smart structuring vẫn né được",
        "Round-tripping": "Circular flag bắt tốt — FN rate thấp là tốt",
        "Fan-in/Fan-out": "Fan_out_ratio feature bắt khá tốt",
        "Unclassified":   "Fraud không rõ pattern — cần thêm feature domain-specific",
    }
    base = comments.get(typo, "")
    severity = "⚠ CẦN CẢI THIỆN" if (rate or 0) > 0.40 else ("✓ Ổn" if (rate or 0) < 0.20 else "→ Chấp nhận được")
    return f"{severity}. {base}"


def _fp_reason(cluster: str) -> str:
    reasons = {
        "High-volume merchant":                 "Sender activity cao + nhiều txn → trông giống smurfing",
        "Payroll/payout":                       "Round number + multiple recipients → trông giống structuring",
        "High-value legit transfer":            "amount_percentile_bank cao → trigger is_high_value",
        "New account legit":                    "sender_activity thấp → zscore không ổn định",
        "Giao dịch theo chu kỳ":               "Txn pattern đều đặn → fan_out_ratio trung bình, bank_pair ổn định",
        "Người dùng thường xuyên chuyển tiền": "Sender zscore bình thường — ít risk",
        "Other legit":                          "Chưa phân loại rõ",
    }
    return reasons.get(cluster, "Chưa phân tích")


# ══════════════════════════════════════════════════════════════════════════════
# 5.  MULTI-TIER THRESHOLD
# ══════════════════════════════════════════════════════════════════════════════

def tier_analysis(y_true, y_score):
    print("\n── Multi-Tier Threshold Analysis ───────────────────────────────")
    n_total = len(y_true)
    n_fraud = int(y_true.sum())
    results = {}

    for tier, cfg in TIERS.items():
        lo, hi = cfg["min"], cfg["max"]
        mask_tier  = (y_score >= lo) & (y_score < hi)
        n_tier     = int(mask_tier.sum())
        n_fraud_in = int((mask_tier & (y_true == 1)).sum())
        n_legit_in = int((mask_tier & (y_true == 0)).sum())
        precision  = n_fraud_in / n_tier if n_tier > 0 else 0.0
        recall_contrib = n_fraud_in / n_fraud if n_fraud > 0 else 0.0

        # Estimate daily alert volume (scale test to TXN_PER_DAY)
        scale = TXN_PER_DAY / n_total
        daily_alerts = int(n_tier * scale)
        daily_reviewers_needed = max(1, int(daily_alerts * 0.5 / 8 / 60 + 0.5))  # 0.5h review * 8h shift

        results[tier] = {
            "score_range": f"[{lo:.2f}, {hi:.2f})",
            "action": cfg["action"],
            "sla": cfg["sla"],
            "n_in_tier": n_tier,
            "n_fraud": n_fraud_in,
            "n_legit": n_legit_in,
            "precision": round(precision, 4),
            "recall_contribution": round(recall_contrib, 4),
            "daily_alert_estimate": daily_alerts,
            "reviewers_needed_per_shift": daily_reviewers_needed,
        }
        print(f"  [{tier:<8}] {lo:.2f}–{hi:.2f} | n={n_tier:>7,} | "
              f"prec={precision:.1%} | recall_contrib={recall_contrib:.1%} | "
              f"daily_alert≈{daily_alerts:>5,}")

    return results


# ══════════════════════════════════════════════════════════════════════════════
# 6.  COST-BENEFIT / COST-SENSITIVE THRESHOLD OPTIMIZATION
# ══════════════════════════════════════════════════════════════════════════════

def cost_benefit_analysis(y_true, y_score):
    print("\n── Cost-Benefit / Cost-Sensitive Threshold Optimization ────────")
    thresholds = np.arange(0.50, 1.00, 0.01)
    scale = TXN_PER_DAY / len(y_true)  # scale test → daily

    best_cost   = np.inf
    best_thresh = 0.9537
    results     = []

    for t in thresholds:
        y_pred = (y_score >= t).astype(int)
        tn = int(((y_true == 0) & (y_pred == 0)).sum())
        fp = int(((y_true == 0) & (y_pred == 1)).sum())
        fn = int(((y_true == 1) & (y_pred == 0)).sum())
        tp = int(((y_true == 1) & (y_pred == 1)).sum())

        alerts_daily = int((tp + fp) * scale)
        fn_daily     = int(fn * scale)
        fp_daily     = int(fp * scale)

        cost = fn_daily * COST_FN + fp_daily * COST_FP + alerts_daily * COST_REVIEW
        prec = tp / (tp + fp + 1e-9)
        rec  = tp / (tp + fn + 1e-9)

        results.append({
            "threshold": round(float(t), 2),
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(prec, 4),
            "recall":    round(rec,  4),
            "daily_alerts": alerts_daily,
            "daily_fn":     fn_daily,
            "daily_fp":     fp_daily,
            "expected_daily_cost_usd": int(cost),
        })

        if cost < best_cost:
            best_cost   = cost
            best_thresh = float(t)

    # Print top-10 cheapest thresholds
    sorted_r = sorted(results, key=lambda x: x["expected_daily_cost_usd"])
    print(f"  Cost assumptions: FN=${COST_FN:,}  FP=${COST_FP}  Review=${COST_REVIEW}/alert  TxnPerDay={TXN_PER_DAY:,}")
    print(f"  {'Threshold':>10} {'Precision':>10} {'Recall':>8} {'DailyAlerts':>12} {'DailyCost$':>12}")
    for r in sorted_r[:10]:
        marker = " ◀ OPTIMAL" if abs(r["threshold"] - best_thresh) < 0.005 else ""
        print(f"  {r['threshold']:>10.2f} {r['precision']:>10.1%} {r['recall']:>8.1%} "
              f"{r['daily_alerts']:>12,} {r['expected_daily_cost_usd']:>12,}{marker}")

    current = next(r for r in results if abs(r["threshold"] - 0.9537) < 0.01)
    print(f"\n  Current threshold 0.9537: daily_cost=${current['expected_daily_cost_usd']:,}  alerts/day={current['daily_alerts']:,}")
    print(f"  Optimal threshold {best_thresh:.2f}:  daily_cost=${int(best_cost):,}")
    print(f"  Saving: ${current['expected_daily_cost_usd'] - int(best_cost):,}/day")

    return {
        "cost_assumptions": {
            "cost_fn_usd":     COST_FN,
            "cost_fp_usd":     COST_FP,
            "cost_review_usd": COST_REVIEW,
            "txn_per_day":     TXN_PER_DAY,
        },
        "optimal_threshold": round(best_thresh, 2),
        "optimal_daily_cost_usd": int(best_cost),
        "current_threshold_095": {
            "threshold": 0.9537,
            "daily_alerts": current["daily_alerts"],
            "daily_cost_usd": current["expected_daily_cost_usd"],
        },
        "top10_cheapest_thresholds": sorted_r[:10],
        "full_curve": results,
    }


# ══════════════════════════════════════════════════════════════════════════════
# 7.  OUT-OF-TIME VALIDATION
# ══════════════════════════════════════════════════════════════════════════════

def out_of_time_validation(train_metrics: dict, val_metrics: dict, test_metrics: dict) -> dict:
    """
    Dữ liệu đã được split chronologically trong prepare_ibm_dataset.py:
    - train: 70% rows sớm nhất (theo timestamp)
    - val:   15% tiếp theo
    - test:  15% mới nhất → đây chính là out-of-time test

    So sánh performance trên 3 splits để xác nhận không overfitting temporal.
    """
    print("\n── Out-of-Time Validation ──────────────────────────────────────")
    for split, m in [("Train (70% earliest)", train_metrics), ("Val (15% mid)", val_metrics), ("Test/OOT (15% latest)", test_metrics)]:
        print(f"  [{split:<22}] AUC={m['roc_auc']:.4f}  PR-AUC={m['pr_auc']:.4f}  "
              f"F1={m['f1']:.4f}  Prec={m['precision']:.4f}  Recall={m['recall']:.4f}")

    auc_drop = round(train_metrics["roc_auc"] - test_metrics["roc_auc"], 4)
    stable = auc_drop < 0.02
    print(f"\n  AUC drop train→test: {auc_drop:+.4f}  → {'✓ Ổn định (< 0.02)' if stable else '⚠ Có temporal drift!'}")

    return {
        "method": "Chronological split (70% train / 15% val / 15% test) — baked into prepare_ibm_dataset.py",
        "splits": {
            "train": train_metrics,
            "val":   val_metrics,
            "test_oot": test_metrics,
        },
        "auc_drop_train_to_oot": auc_drop,
        "temporal_stable": stable,
        "limitation": "Timestamp granularity giới hạn bởi HI-Large dataset; dùng NTILE(100) để chia chronologically",
    }


# ══════════════════════════════════════════════════════════════════════════════
# 8.  THRESHOLD CONFIG (multi-tier JSON)
# ══════════════════════════════════════════════════════════════════════════════

def build_threshold_config(best_single: float, cost_optimal: float, tier_results: dict) -> dict:
    return {
        "model_version":     "ibm-v4.0",
        "single_threshold":  best_single,
        "cost_optimal_threshold": cost_optimal,
        "multi_tier": {
            tier: {
                "score_min":  cfg["min"],
                "score_max":  cfg["max"],
                "action":     cfg["action"],
                "sla":        cfg["sla"],
                "precision":  tier_results[tier]["precision"],
                "recall_contribution": tier_results[tier]["recall_contribution"],
                "daily_alert_estimate": tier_results[tier]["daily_alert_estimate"],
            }
            for tier, cfg in TIERS.items()
        },
        "recommendation": (
            f"Dùng CRITICAL≥0.99 để auto-block; HIGH [0.95,0.99) cho manual 4h; "
            f"MEDIUM [0.85,0.95) cho queue 24h. "
            f"Cost-optimal single threshold = {cost_optimal:.2f}."
        ),
    }


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", type=int, default=None,
                        help="Subsample test set (e.g. 300000) for faster dev run")
    parser.add_argument("--sample-train", type=int, default=200000,
                        help="Subsample train set for val metrics (large; default 200K)")
    args = parser.parse_args()

    t_start = time.time()

    # ── Load ──────────────────────────────────────────────────────────────
    et, cb, hg, ano, meta_bundle, manifest = load_models()
    threshold = manifest["best_threshold"]

    print("\nLoading data splits...")
    X_train, y_train, df_train = load_split("train", sample=args.sample_train)
    X_val,   y_val,   df_val   = load_split("val",   sample=args.sample)
    X_test,  y_test,  df_test  = load_split("test",  sample=args.sample)

    # ── Score all splits ──────────────────────────────────────────────────
    print("\nScoring splits (this takes a few minutes)...")
    t0 = time.time(); scores_train, _ = score_with_ensemble(et, cb, hg, ano, meta_bundle, X_train); print(f"  train scored in {time.time()-t0:.1f}s")
    t0 = time.time(); scores_val,   _ = score_with_ensemble(et, cb, hg, ano, meta_bundle, X_val);   print(f"  val   scored in {time.time()-t0:.1f}s")
    t0 = time.time(); scores_test,  _ = score_with_ensemble(et, cb, hg, ano, meta_bundle, X_test);  print(f"  test  scored in {time.time()-t0:.1f}s")

    # ── Metrics ───────────────────────────────────────────────────────────
    print("\nComputing metrics...")
    train_m = compute_all_metrics(y_train, scores_train, threshold)
    val_m   = compute_all_metrics(y_val,   scores_val,   threshold)
    test_m  = compute_all_metrics(y_test,  scores_test,  threshold)

    print(f"\n{'Split':<6}  {'ROC-AUC':>8}  {'PR-AUC':>8}  {'F1':>6}  {'Prec':>6}  {'Recall':>7}  {'TP':>7}  {'FP':>7}  {'FN':>7}  {'TN':>10}")
    for label, m in [("TRAIN", train_m), ("VAL", val_m), ("TEST", test_m)]:
        print(f"{label:<6}  {m['roc_auc']:>8.4f}  {m['pr_auc']:>8.4f}  {m['f1']:>6.4f}  "
              f"{m['precision']:>6.4f}  {m['recall']:>7.4f}  {m['tp']:>7,}  "
              f"{m['fp']:>7,}  {m['fn']:>7,}  {m['tn']:>10,}")

    # ── Error Analysis (on full test set for accuracy) ─────────────────────
    # Use full test parquet for typology inference
    import polars as pl
    df_test_full = pl.read_parquet(DATA_DIR / "test.parquet")
    X_test_full  = df_test_full.select(NUMERIC_FEATURES).to_numpy().astype(np.float32)
    X_test_full  = np.nan_to_num(X_test_full, nan=0.0, posinf=0.0, neginf=0.0)
    y_test_full  = df_test_full["is_laundering"].to_numpy().astype(np.int8)

    if args.sample:
        # Use sampled for speed
        err_analysis = error_analysis(y_test, scores_test, df_test, threshold)
    else:
        scores_test_full, _ = score_with_ensemble(et, cb, hg, ano, meta_bundle, X_test_full)
        err_analysis = error_analysis(y_test_full, scores_test_full, df_test_full, threshold)

    # ── Out-of-time validation ─────────────────────────────────────────────
    oot_result = out_of_time_validation(train_m, val_m, test_m)

    # ── Multi-tier threshold ───────────────────────────────────────────────
    tier_results = tier_analysis(y_test, scores_test)

    # ── Cost-benefit ───────────────────────────────────────────────────────
    cb_result = cost_benefit_analysis(y_test, scores_test)

    # ── Threshold config ───────────────────────────────────────────────────
    threshold_cfg = build_threshold_config(threshold, cb_result["optimal_threshold"], tier_results)

    # ── Score statistics ───────────────────────────────────────────────────
    score_stats = {
        "mean":  round(float(scores_test.mean()), 4),
        "std":   round(float(scores_test.std()),  4),
        "p50":   round(float(np.percentile(scores_test, 50)), 4),
        "p90":   round(float(np.percentile(scores_test, 90)), 4),
        "p95":   round(float(np.percentile(scores_test, 95)), 4),
        "p99":   round(float(np.percentile(scores_test, 99)), 4),
        "p999":  round(float(np.percentile(scores_test, 99.9)), 4),
        "fraud_mean_score": round(float(scores_test[y_test == 1].mean()), 4),
        "legit_mean_score": round(float(scores_test[y_test == 0].mean()), 4),
    }
    print(f"\n  Score stats (test): mean={score_stats['mean']}  p95={score_stats['p95']}  p99={score_stats['p99']}")
    print(f"  Fraud mean score: {score_stats['fraud_mean_score']}  |  Legit mean score: {score_stats['legit_mean_score']}")

    elapsed = round(time.time() - t_start, 1)

    # ── Assemble full report ───────────────────────────────────────────────
    report = {
        "report_type":   "P0 Production Validation — V4-20M",
        "model_version": manifest["model_version"],
        "generated_at":  __import__("datetime").datetime.now().isoformat(),
        "elapsed_seconds": elapsed,
        "overall_metrics": {
            "train": train_m,
            "val":   val_m,
            "test":  test_m,
        },
        "score_statistics": score_stats,
        "error_analysis": err_analysis,
        "out_of_time_validation": oot_result,
        "multi_tier_threshold": tier_results,
        "cost_benefit": cb_result,
        "threshold_config": threshold_cfg,
        "notes": [
            "Typology labels inferred từ feature heuristics (không có ground-truth typology trong HI-Large)",
            "Out-of-time test = test split (15% most recent chronologically)",
            f"Score với threshold {threshold}: test precision={test_m['precision']:.3f}, recall={test_m['recall']:.3f}",
        ],
    }

    out_path = REPORT_DIR / "validation_report.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n✓ Validation report saved → {out_path}  ({out_path.stat().st_size // 1024} KB)")

    # Save threshold config separately (dùng bởi service.py)
    tier_cfg_path = MODELS_DIR / "threshold_config.json"
    tier_cfg_path.write_text(json.dumps(threshold_cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"✓ Threshold config saved → {tier_cfg_path}")

    print(f"\n{'='*60}")
    print(f"V4-20M Validation hoàn thành trong {elapsed}s")
    print(f"  TEST AUC-ROC : {test_m['roc_auc']}")
    print(f"  TEST PR-AUC  : {test_m['pr_auc']}")
    print(f"  TEST F1      : {test_m['f1']}")
    print(f"  TEST Prec    : {test_m['precision']}")
    print(f"  TEST Recall  : {test_m['recall']}")
    print(f"  TP={test_m['tp']:,}  FP={test_m['fp']:,}  FN={test_m['fn']:,}  TN={test_m['tn']:,}")
    print(f"  Optimal cost threshold: {cb_result['optimal_threshold']}")
    print(f"{'='*60}")

    return report


if __name__ == "__main__":
    main()
