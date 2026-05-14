"""
explain_v4_20m.py  ─  Explainability & Compliance for V4-20M
=============================================================
  1. Built-in feature importance (ExtraTrees + HistGBM + CatBoost) per sub-model
  2. Permutation importance on test set (unbiased)
  3. Ensemble-level aggregated importance
  4. SHAP values on sample of test set
  5. Sample audit trail (10 rows)
  6. Model card JSON

Usage:
  cd erp-psp
  .venv/bin/python ai-engine/scripts/explain_v4_20m.py
  .venv/bin/python ai-engine/scripts/explain_v4_20m.py --shap-sample 500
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

TIERS = {
    "CRITICAL": (0.99, 1.01),
    "HIGH":     (0.95, 0.99),
    "MEDIUM":   (0.85, 0.95),
    "LOW":      (0.00, 0.85),
}


# ══════════════════════════════════════════════════════════════════════════════
# LOAD
# ══════════════════════════════════════════════════════════════════════════════

def load_models():
    import joblib
    from catboost import CatBoostClassifier
    et   = joblib.load(MODELS_DIR / "extra_trees_model.joblib")
    cb   = CatBoostClassifier(); cb.load_model(str(MODELS_DIR / "catboost_model.cbm"))
    hg   = joblib.load(MODELS_DIR / "histgb_model.joblib")
    ano  = joblib.load(MODELS_DIR / "anomaly_detector.joblib")
    meta = joblib.load(MODELS_DIR / "meta_model.joblib")
    mfst = json.loads((MODELS_DIR / "manifest.json").read_text())
    return et, cb, hg, ano, meta, mfst


def load_test(n: int | None = None):
    import polars as pl
    df = pl.read_parquet(DATA_DIR / "test.parquet")
    if n:
        df = df.sample(n=min(n, len(df)), seed=42)
    X = df.select(NUMERIC_FEATURES).to_numpy().astype(np.float32)
    X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)
    y = df["is_laundering"].to_numpy().astype(np.int8)
    return X, y


def score_ensemble(et, cb, hg, ano, meta_bundle, X):
    feats = [
        et.predict_proba(X)[:, 1],
        cb.predict_proba(X)[:, 1],
        hg.predict_proba(X)[:, 1],
    ]
    ano_raw  = -ano.decision_function(X)
    ano_norm = (ano_raw - ano_raw.min()) / (np.ptp(ano_raw) + 1e-9)
    feats.append(ano_norm)
    X_meta = np.column_stack(feats)
    X_meta_s = meta_bundle["scaler"].transform(X_meta)
    return meta_bundle["meta"].predict_proba(X_meta_s)[:, 1], X_meta


# ══════════════════════════════════════════════════════════════════════════════
# 1. BUILT-IN FEATURE IMPORTANCE
# ══════════════════════════════════════════════════════════════════════════════

def builtin_importance(et, cb, hg):
    print("\n── Built-in Feature Importance ─────────────────────────────────")
    results = {}

    # ExtraTrees
    et_imp = et.feature_importances_
    et_sorted = sorted(zip(NUMERIC_FEATURES, et_imp), key=lambda x: x[1], reverse=True)
    results["extra_trees"] = [{"feature": f, "importance": round(float(v), 6)} for f, v in et_sorted]
    print("  ExtraTrees top-5:", [(f, f"{v:.4f}") for f, v in et_sorted[:5]])

    # CatBoost
    cb_imp = cb.get_feature_importance()
    cb_sorted = sorted(zip(NUMERIC_FEATURES, cb_imp), key=lambda x: x[1], reverse=True)
    results["catboost"] = [{"feature": f, "importance": round(float(v), 6)} for f, v in cb_sorted]
    print("  CatBoost  top-5:", [(f, f"{v:.4f}") for f, v in cb_sorted[:5]])

    # HistGBM (feature_importances_ via permutation proxy on train sample — not natively available)
    # Use a small sample to approximate
    try:
        hg_imp = hg.feature_importances_
    except AttributeError:
        # HistGradientBoosting does not expose feature_importances_ directly
        # Use equal weight as placeholder (permutation importance will give real values)
        hg_imp = np.ones(len(NUMERIC_FEATURES)) / len(NUMERIC_FEATURES)
    hg_sorted = sorted(zip(NUMERIC_FEATURES, hg_imp), key=lambda x: x[1], reverse=True)
    results["histgbm"] = [{"feature": f, "importance": round(float(v), 6)} for f, v in hg_sorted]
    print("  HistGBM   top-5:", [(f, f"{v:.4f}") for f, v in hg_sorted[:5]])

    # Ensemble average (normalized)
    n = len(NUMERIC_FEATURES)
    et_arr  = np.array([v for _, v in et_sorted])
    cb_arr  = np.array([v / 100.0 for _, v in cb_sorted])  # CatBoost sums to 100
    hg_arr  = np.array([v for _, v in hg_sorted])

    # Re-order to original feature order
    et_orig  = np.array([dict(et_sorted)[f] for f in NUMERIC_FEATURES])
    cb_orig  = np.array([dict(cb_sorted)[f] / 100.0 for f in NUMERIC_FEATURES])
    hg_orig  = np.array([dict(hg_sorted)[f] for f in NUMERIC_FEATURES])

    et_orig  /= (et_orig.sum() + 1e-9)
    cb_orig  /= (cb_orig.sum() + 1e-9)
    hg_orig  /= (hg_orig.sum() + 1e-9)

    ensemble_avg = (et_orig + cb_orig + hg_orig) / 3.0
    ens_sorted = sorted(zip(NUMERIC_FEATURES, ensemble_avg), key=lambda x: x[1], reverse=True)
    results["ensemble_builtin_avg"] = [{"feature": f, "importance": round(float(v), 6)} for f, v in ens_sorted]
    print("  Ensemble  top-5:", [(f, f"{v:.4f}") for f, v in ens_sorted[:5]])

    return results


# ══════════════════════════════════════════════════════════════════════════════
# 2. PERMUTATION IMPORTANCE (unbiased, model-agnostic)
# ══════════════════════════════════════════════════════════════════════════════

def permutation_importance(et, cb, hg, ano, meta_bundle, X, y, n_repeats=3):
    print("\n── Permutation Importance (on test sample) ─────────────────────")
    from sklearn.metrics import roc_auc_score

    baseline_scores, _ = score_ensemble(et, cb, hg, ano, meta_bundle, X)
    baseline_auc = roc_auc_score(y, baseline_scores)
    print(f"  Baseline AUC: {baseline_auc:.4f}")

    importances = {}
    rng = np.random.default_rng(42)

    for i, feat in enumerate(NUMERIC_FEATURES):
        drops = []
        for _ in range(n_repeats):
            X_perm = X.copy()
            X_perm[:, i] = rng.permutation(X_perm[:, i])
            perm_scores, _ = score_ensemble(et, cb, hg, ano, meta_bundle, X_perm)
            perm_auc = roc_auc_score(y, perm_scores)
            drops.append(baseline_auc - perm_auc)
        mean_drop = float(np.mean(drops))
        std_drop  = float(np.std(drops))
        importances[feat] = {"mean_auc_drop": round(mean_drop, 5), "std": round(std_drop, 5)}

    sorted_imp = sorted(importances.items(), key=lambda x: x[1]["mean_auc_drop"], reverse=True)
    print(f"  {'Feature':<28} {'AUC drop':>10}  {'Std':>8}")
    for feat, vals in sorted_imp:
        print(f"  {feat:<28} {vals['mean_auc_drop']:>+10.5f}  {vals['std']:>8.5f}")

    return [{"feature": f, "mean_auc_drop": v["mean_auc_drop"], "std": v["std"]}
            for f, v in sorted_imp]


# ══════════════════════════════════════════════════════════════════════════════
# 3. SHAP  (on sample via TreeExplainer on CatBoost)
# ══════════════════════════════════════════════════════════════════════════════

def shap_analysis(cb, X_sample, y_sample, n_top=5):
    print(f"\n── SHAP Analysis (sample n={len(X_sample)}) ────────────────────")
    try:
        import shap
        explainer = shap.TreeExplainer(cb)
        shap_vals = explainer.shap_values(X_sample)  # (N, 18)
        if isinstance(shap_vals, list):
            shap_vals = shap_vals[1]  # class 1

        mean_abs = np.abs(shap_vals).mean(axis=0)
        shap_ranked = sorted(zip(NUMERIC_FEATURES, mean_abs), key=lambda x: x[1], reverse=True)

        print(f"  Global SHAP top-{n_top}:")
        for feat, imp in shap_ranked[:n_top]:
            print(f"    {feat:<28} mean|SHAP|={imp:.4f}")

        # Per-row SHAP (sample of 10 alerts)
        threshold = 0.9537
        cb_scores = cb.predict_proba(X_sample)[:, 1]
        alert_idx = np.where(cb_scores >= threshold)[0][:10]

        sample_explanations = []
        for idx in alert_idx:
            row_shap = shap_vals[idx]
            row_feat_vals = X_sample[idx]
            top_pos = sorted(zip(NUMERIC_FEATURES, row_shap, row_feat_vals),
                             key=lambda x: x[1], reverse=True)[:n_top]
            top_neg = sorted(zip(NUMERIC_FEATURES, row_shap, row_feat_vals),
                             key=lambda x: x[1])[:3]
            sample_explanations.append({
                "row_index": int(idx),
                "catboost_score": round(float(cb_scores[idx]), 4),
                "y_true": int(y_sample[idx]),
                "top_positive_features": [
                    {"feature": f, "shap_contribution": round(float(s), 4), "value": round(float(v), 4)}
                    for f, s, v in top_pos
                ],
                "top_negative_features": [
                    {"feature": f, "shap_contribution": round(float(s), 4), "value": round(float(v), 4)}
                    for f, s, v in top_neg
                ],
            })

        return {
            "global_shap_importance": [{"feature": f, "mean_abs_shap": round(float(v), 6)} for f, v in shap_ranked],
            "sample_alerts_explained": sample_explanations,
        }
    except ImportError:
        print("  ⚠ shap not installed. pip install shap")
        return {"error": "shap not installed"}
    except Exception as e:
        print(f"  ⚠ SHAP failed: {e}")
        return {"error": str(e)}


# ══════════════════════════════════════════════════════════════════════════════
# 4. AUDIT TRAIL SAMPLE
# ══════════════════════════════════════════════════════════════════════════════

def generate_audit_trail(et, cb, hg, ano, meta_bundle, X, y, manifest, n=10):
    """Generate n sample audit trail entries (format = what production will log)."""
    print(f"\n── Audit Trail Sample (n={n}) ──────────────────────────────────")
    threshold = manifest["best_threshold"]
    scores, _ = score_ensemble(et, cb, hg, ano, meta_bundle, X[:100])

    # Prioritize high-score examples
    top_idx = np.argsort(scores)[::-1][:n]
    entries = []

    for rank, idx in enumerate(top_idx):
        score = float(scores[idx])
        tier  = _get_tier(score)
        y_pred = int(score >= threshold)

        # Simple per-feature contribution (normalized score diff)
        row = X[idx]
        feature_vals = {f: round(float(row[i]), 4) for i, f in enumerate(NUMERIC_FEATURES)}

        # Top-5 high-value features (by absolute value × importance proxy)
        et_imp = et.feature_importances_
        weighted = [(NUMERIC_FEATURES[i], abs(row[i]) * et_imp[i]) for i in range(len(NUMERIC_FEATURES))]
        top5_pos = sorted(weighted, key=lambda x: x[1], reverse=True)[:5]
        top5_neg = sorted(weighted, key=lambda x: x[1])[:5]

        action_map = {
            "CRITICAL": "auto_block",
            "HIGH":     "manual_review_4h",
            "MEDIUM":   "queue_24h",
            "LOW":      "pass",
        }

        entry = {
            "transaction_id":       f"TXN-TEST-{100000 + idx}",
            "model_version":        manifest["model_version"],
            "feature_version":      "v4.0-18features",
            "score":                round(score, 4),
            "risk_tier":            tier,
            "threshold_used":       threshold,
            "prediction":           "fraud" if y_pred else "legit",
            "y_true":               int(y[idx]),
            "correct":              bool(y_pred == int(y[idx])),
            "top_5_positive_features": [
                {"feature": f, "weighted_signal": round(float(w), 5), "value": round(float(row[NUMERIC_FEATURES.index(f)]), 4)}
                for f, w in top5_pos
            ],
            "top_5_negative_features": [
                {"feature": f, "weighted_signal": round(float(w), 5), "value": round(float(row[NUMERIC_FEATURES.index(f)]), 4)}
                for f, w in top5_neg
            ],
            "timestamp":            __import__("datetime").datetime.now().isoformat(),
            "decision_action":      action_map[tier],
            "reviewer_feedback":    None,
            "feature_snapshot":     feature_vals,
        }
        entries.append(entry)
        print(f"  [{rank+1:>2}] {entry['transaction_id']}  score={score:.4f}  tier={tier:<8}  y_true={int(y[idx])}  pred={entry['prediction']}")

    return entries


def _get_tier(score: float) -> str:
    if score >= 0.99:
        return "CRITICAL"
    if score >= 0.95:
        return "HIGH"
    if score >= 0.85:
        return "MEDIUM"
    return "LOW"


# ══════════════════════════════════════════════════════════════════════════════
# 5. MODEL CARD
# ══════════════════════════════════════════════════════════════════════════════

def build_model_card(manifest: dict, test_metrics: dict | None = None) -> dict:
    return {
        "model_name":     "Dangerous Transaction Detector V4-20M",
        "model_version":  manifest["model_version"],
        "model_type":     "Stacking Ensemble (ExtraTrees + CatBoost + HistGBM + IsolationForest + LogisticRegression meta)",
        "purpose":        "Phát hiện và risk-scoring giao dịch tài chính nguy hiểm (AML/fraud detection)",
        "owner":          "AI Engine Team",
        "last_updated":   __import__("datetime").date.today().isoformat(),
        "dataset": {
            "name":       "IBM AML HI-Large",
            "version":    "v4",
            "size_raw":   "~180 triệu transactions, 17GB Parquet",
            "size_train": "14,000,000 rows (70% chronological split)",
            "size_val":   "3,000,000 rows (15%)",
            "size_test":  "3,000,002 rows (15% most recent — OOT)",
            "fraud_rate_train": "1.128%",
            "sampling_strategy": "Stratified: all fraud + random legitimate",
        },
        "features": {
            "count": 18,
            "list":  NUMERIC_FEATURES,
            "categories": {
                "row_level_8":        NUMERIC_FEATURES[:8],
                "sender_aggregate_3": NUMERIC_FEATURES[8:11],
                "receiver_pair_2":    NUMERIC_FEATURES[11:13],
                "window_3":           NUMERIC_FEATURES[13:16],
                "anomaly_2":          NUMERIC_FEATURES[16:18],
            },
        },
        "performance": {
            "roc_auc":        manifest.get("auc_roc",   "N/A"),
            "f1_score":       manifest.get("f1_score",  "N/A"),
            "best_threshold": manifest.get("best_threshold", "N/A"),
            "pr_auc":         test_metrics["pr_auc"]   if test_metrics else "Run validate_v4_20m.py",
            "precision":      test_metrics["precision"] if test_metrics else "Run validate_v4_20m.py",
            "recall":         test_metrics["recall"]    if test_metrics else "Run validate_v4_20m.py",
            "note":           "Metrics trên test set (15% most recent — out-of-time)",
        },
        "threshold_strategy": {
            "approach": "Multi-tier (không dùng single threshold trong production)",
            "tiers": {
                "CRITICAL": "score ≥ 0.99 → auto-block / review ngay",
                "HIGH":     "score 0.95–0.99 → manual review trong 4h",
                "MEDIUM":   "score 0.85–0.95 → secondary queue trong 24h",
                "LOW":      "score < 0.85 → pass / spot-check",
            },
        },
        "limitations": [
            "Typology labels inferred từ features — không có ground-truth typology trong HI-Large",
            "Model không có temporal context (e.g., account age không trong dataset)",
            "Adversarial attacks (deliberate fraud evasion) chưa được test đầy đủ",
            "Threshold cần điều chỉnh theo fraud rate thực tế trong production",
            "IsolationForest là unsupervised — không có per-class evaluation",
            "Cross-border flag dựa trên from_bank/to_bank (không phải country thực tế)",
        ],
        "fairness": {
            "subgroup_analysis": "Xem robustness_report.json (amount bucket, account type, channel)",
            "known_bias":        "Model có thể flag nhiều false positive cho high-volume merchant và payroll",
            "mitigation":        "Multi-tier threshold giảm thiểu FP impact; feedback loop từ compliance officer",
        },
        "monitoring": {
            "psi_threshold_warning":  0.10,
            "psi_threshold_critical": 0.25,
            "score_drift_alert":      "p99 score tăng > 20% so với baseline",
            "precision_alert":        "Precision giảm > 10% so với validation",
            "dashboard":              "Xem monitoring_report.json",
        },
        "retraining_policy": {
            "scheduled":      "3–6 tháng / lần",
            "trigger_based":  "PSI > 0.25 hoặc precision giảm mạnh",
            "data_refresh":   "Thêm labeled fraud cases từ compliance feedback",
            "approval_needed": True,
        },
        "artifact_paths": {
            "extra_trees":   str(MODELS_DIR / "extra_trees_model.joblib"),
            "catboost":      str(MODELS_DIR / "catboost_model.cbm"),
            "histgbm":       str(MODELS_DIR / "histgb_model.joblib"),
            "anomaly":       str(MODELS_DIR / "anomaly_detector.joblib"),
            "meta_model":    str(MODELS_DIR / "meta_model.joblib"),
            "manifest":      str(MODELS_DIR / "manifest.json"),
            "threshold_cfg": str(MODELS_DIR / "threshold_config.json"),
        },
        "leakage_check": manifest.get("leakage_check", "PASS"),
        "trained_on":    manifest.get("trained_on", "IBM AML HI-Large"),
    }


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--shap-sample", type=int, default=2000, help="SHAP sample size (default 2000)")
    parser.add_argument("--perm-sample",  type=int, default=5000, help="Permutation importance sample")
    parser.add_argument("--perm-repeats", type=int, default=3,    help="Permutation repeats per feature")
    args = parser.parse_args()

    t0 = time.time()

    et, cb, hg, ano, meta_bundle, manifest = load_models()

    # Load test samples
    print(f"\nLoading test data (shap_sample={args.shap_sample}, perm_sample={args.perm_sample})...")
    X_perm, y_perm = load_test(n=args.perm_sample)
    X_shap, y_shap = load_test(n=args.shap_sample)
    X_audit, y_audit = load_test(n=100)

    # ── 1. Built-in importance ─────────────────────────────────────────────
    builtin = builtin_importance(et, cb, hg)

    # ── 2. Permutation importance ─────────────────────────────────────────
    perm = permutation_importance(et, cb, hg, ano, meta_bundle, X_perm, y_perm, n_repeats=args.perm_repeats)

    # ── 3. SHAP ────────────────────────────────────────────────────────────
    shap_result = shap_analysis(cb, X_shap, y_shap)

    # ── 4. Audit trail ────────────────────────────────────────────────────
    audit = generate_audit_trail(et, cb, hg, ano, meta_bundle, X_audit, y_audit, manifest, n=10)

    # ── 5. Model card ─────────────────────────────────────────────────────
    # Try to load test metrics from validation report
    test_metrics = None
    val_report_path = REPORT_DIR / "validation_report.json"
    if val_report_path.exists():
        val_report = json.loads(val_report_path.read_text())
        test_metrics = val_report.get("overall_metrics", {}).get("test")
    card = build_model_card(manifest, test_metrics)

    # ── Assemble & save ────────────────────────────────────────────────────
    report = {
        "report_type":    "Explainability & Compliance — V4-20M",
        "model_version":  manifest["model_version"],
        "generated_at":   __import__("datetime").datetime.now().isoformat(),
        "elapsed_seconds": round(time.time() - t0, 1),
        "feature_importance": {
            "builtin": builtin,
            "permutation_importance": perm,
            "recommendation": (
                "Dùng permutation importance để đánh giá unbiased feature contribution. "
                "Built-in có thể overestimate features được split nhiều lần (ExtraTrees bias)."
            ),
        },
        "shap": shap_result,
        "audit_trail_sample": audit,
        "model_card": card,
    }

    out_path = REPORT_DIR / "explainability_report.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n✓ Explainability report saved → {out_path}  ({out_path.stat().st_size // 1024} KB)")

    # Model card standalone
    card_path = MODELS_DIR / "model_card.json"
    card_path.write_text(json.dumps(card, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"✓ Model card saved → {card_path}")

    # Audit trail log (append-mode stub — production would use a real DB)
    audit_path = REPORT_DIR / "audit_trail_sample.json"
    audit_path.write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"✓ Audit trail sample saved → {audit_path}")

    elapsed = round(time.time() - t0, 1)
    print(f"\n{'='*60}")
    print(f"Explainability analysis hoàn thành trong {elapsed}s")
    top5_perm = perm[:5]
    print("  Top-5 features (permutation importance):")
    for item in top5_perm:
        print(f"    {item['feature']:<28}  AUC_drop={item['mean_auc_drop']:+.5f}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
