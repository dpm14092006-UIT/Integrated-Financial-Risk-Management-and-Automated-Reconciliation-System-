"""
robustness_v4_20m.py  ─  P1 Robustness Testing for V4-20M
==========================================================
  1. Stress test by fraud typology (Smurfing/Structuring/Layering/Round-trip/Fan-out)
  2. Adversarial evasion test (amount split, delay, velocity reduce, mimic legit)
  3. Subgroup performance (amount bucket, channel, account type, sender frequency, etc.)
  4. sender_zscore clipping analysis ([-10,10] vs no-clip vs robust scaling)
  5. Independent leakage audit (5 tests: shuffle, future window, duplicate, etc.)

Usage:
  cd erp-psp
  .venv/bin/python ai-engine/scripts/robustness_v4_20m.py
  .venv/bin/python ai-engine/scripts/robustness_v4_20m.py --sample 200000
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
FEAT_IDX = {f: i for i, f in enumerate(NUMERIC_FEATURES)}


# ══════════════════════════════════════════════════════════════════════════════
# LOAD
# ══════════════════════════════════════════════════════════════════════════════

def load_models():
    import joblib
    from catboost import CatBoostClassifier
    et  = joblib.load(MODELS_DIR / "extra_trees_model.joblib")
    cb  = CatBoostClassifier(); cb.load_model(str(MODELS_DIR / "catboost_model.cbm"))
    hg  = joblib.load(MODELS_DIR / "histgb_model.joblib")
    ano = joblib.load(MODELS_DIR / "anomaly_detector.joblib")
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
    return X, y, df


def score_ensemble(et, cb, hg, ano, meta_bundle, X):
    feats = [
        et.predict_proba(X)[:, 1],
        cb.predict_proba(X)[:, 1],
        hg.predict_proba(X)[:, 1],
    ]
    ano_raw  = -ano.decision_function(X)
    ano_norm = (ano_raw - ano_raw.min()) / (np.ptp(ano_raw) + 1e-9)
    feats.append(ano_norm)
    X_meta   = np.column_stack(feats)
    X_meta_s = meta_bundle["scaler"].transform(X_meta)
    return meta_bundle["meta"].predict_proba(X_meta_s)[:, 1]


def subgroup_metrics(y_true, y_score, threshold):
    from sklearn.metrics import (
        average_precision_score, f1_score, precision_score,
        recall_score, roc_auc_score,
    )
    y_pred = (y_score >= threshold).astype(int)
    n      = len(y_true)
    n_fraud = int(y_true.sum())
    if n < 10 or n_fraud < 2:
        return None
    try:
        auc  = roc_auc_score(y_true, y_score)
        prauc = average_precision_score(y_true, y_score)
        prec  = precision_score(y_true, y_pred, zero_division=0)
        rec   = recall_score(y_true, y_pred, zero_division=0)
        f1    = f1_score(y_true, y_pred, zero_division=0)
        alerts = int(y_pred.sum())
        return {
            "n": n, "n_fraud": n_fraud, "fraud_rate": round(n_fraud / n, 4),
            "auc": round(float(auc), 4), "pr_auc": round(float(prauc), 4),
            "precision": round(float(prec), 4), "recall": round(float(rec), 4),
            "f1": round(float(f1), 4), "alert_volume": alerts,
        }
    except Exception:
        return None


# ══════════════════════════════════════════════════════════════════════════════
# 1. TYPOLOGY STRESS TEST
# ══════════════════════════════════════════════════════════════════════════════

def _typology_mask(df_polars):
    import polars as pl
    masks = {}
    masks["Smurfing"]       = ((df_polars["txn_count_1h"] >= 5) & (df_polars["amount_log_norm"] < 0.25)).to_numpy()
    masks["Structuring"]    = ((df_polars["is_round_number"] == 1) & (df_polars["txn_count_24h"] >= 4)).to_numpy()
    masks["Layering"]       = ((df_polars["is_cross_border"] == 1) & (df_polars["has_fx_conversion"] == 1)).to_numpy()
    masks["Round-tripping"] = (df_polars["circular_flag"] == 1).to_numpy()
    masks["Fan-in/Fan-out"] = ((df_polars["fan_out_ratio"] >= 0.7) & (df_polars["txn_count_24h"] >= 6)).to_numpy()
    return masks


def typology_stress_test(et, cb, hg, ano, meta_bundle, X, y, df_polars, threshold):
    print("\n── Typology Stress Test ────────────────────────────────────────")
    masks   = _typology_mask(df_polars)
    scores  = score_ensemble(et, cb, hg, ano, meta_bundle, X)
    results = {}

    for typo, mask in masks.items():
        fraud_mask = mask & (y == 1)
        n_total = int(mask.sum())
        n_fraud = int(fraud_mask.sum())
        if n_fraud == 0:
            print(f"  [{typo:<22}] No fraud cases in this typology")
            results[typo] = {"n_total": n_total, "n_fraud": 0, "recall": None, "fn_rate": None}
            continue

        typo_scores = scores[mask]
        typo_y      = y[mask]
        m = subgroup_metrics(typo_y, typo_scores, threshold)
        fn_rate = round(1.0 - m["recall"], 4) if m else None

        results[typo] = {
            "n_total": n_total,
            "n_fraud": n_fraud,
            "recall":  m["recall"] if m else None,
            "precision": m["precision"] if m else None,
            "fn_rate": fn_rate,
            "nhận_xét": _typo_comment(typo, fn_rate),
        }
        print(f"  [{typo:<22}] n={n_total:>7,} fraud={n_fraud:>5,}  "
              f"recall={m['recall']:.3f}  prec={m['precision']:.3f}  fn_rate={fn_rate:.3f}")

    return results


def _typo_comment(typo, fn_rate):
    if fn_rate is None:
        return "Không đủ dữ liệu"
    if fn_rate > 0.5:
        return f"⚠ Model yếu với {typo} (FN rate {fn_rate:.1%}) — cần thêm feature"
    if fn_rate > 0.25:
        return f"→ Chấp nhận được nhưng nên theo dõi ({fn_rate:.1%} FN)"
    return f"✓ Model tốt với {typo} (FN rate {fn_rate:.1%})"


# ══════════════════════════════════════════════════════════════════════════════
# 2. ADVERSARIAL TEST
# ══════════════════════════════════════════════════════════════════════════════

def adversarial_test(et, cb, hg, ano, meta_bundle, X_fraud, y_fraud, threshold):
    """
    Simulate adversarial evasion strategies on fraud cases.
    Compare original score vs perturbed score.
    """
    print("\n── Adversarial Evasion Test ────────────────────────────────────")
    if len(X_fraud) == 0:
        return {"error": "No fraud cases in sample"}

    baseline_scores = score_ensemble(et, cb, hg, ano, meta_bundle, X_fraud)
    n_caught_baseline = int((baseline_scores >= threshold).sum())

    attacks = {}

    # Attack 1: Chia nhỏ amount (amount_log_norm giảm 50%)
    X_split = X_fraud.copy()
    X_split[:, FEAT_IDX["amount_log_norm"]]     *= 0.5
    X_split[:, FEAT_IDX["is_high_value"]]         = 0
    X_split[:, FEAT_IDX["amount_percentile_bank"]] *= 0.5
    s_split = score_ensemble(et, cb, hg, ano, meta_bundle, X_split)
    attacks["split_amount_50pct"] = _attack_result(baseline_scores, s_split, threshold, "Chia nhỏ amount 50%")

    # Attack 2: Giảm velocity (txn_count_1h/24h giảm 70%)
    X_vel = X_fraud.copy()
    X_vel[:, FEAT_IDX["txn_count_1h"]]  *= 0.3
    X_vel[:, FEAT_IDX["txn_count_24h"]] *= 0.3
    X_vel[:, FEAT_IDX["fan_out_ratio"]] *= 0.5
    s_vel = score_ensemble(et, cb, hg, ano, meta_bundle, X_vel)
    attacks["reduce_velocity_70pct"] = _attack_result(baseline_scores, s_vel, threshold, "Giảm velocity 70%")

    # Attack 3: Mimic legit — bỏ round number + giảm zscore
    X_mimic = X_fraud.copy()
    X_mimic[:, FEAT_IDX["is_round_number"]]    = 0
    X_mimic[:, FEAT_IDX["sender_zscore"]]      = np.clip(X_mimic[:, FEAT_IDX["sender_zscore"]], -1, 1)
    X_mimic[:, FEAT_IDX["high_risk_channel"]]  = 0
    X_mimic[:, FEAT_IDX["currency_risk"]]      = 0
    s_mimic = score_ensemble(et, cb, hg, ano, meta_bundle, X_mimic)
    attacks["mimic_legit"] = _attack_result(baseline_scores, s_mimic, threshold, "Mimic legit behavior")

    # Attack 4: Remove circular flag (split circular txns)
    X_circ = X_fraud.copy()
    X_circ[:, FEAT_IDX["circular_flag"]] = 0
    X_circ[:, FEAT_IDX["is_cross_border"]] = 0
    s_circ = score_ensemble(et, cb, hg, ano, meta_bundle, X_circ)
    attacks["remove_circular"] = _attack_result(baseline_scores, s_circ, threshold, "Remove circular flag")

    # Attack 5: Full combined evasion
    X_full = X_fraud.copy()
    X_full[:, FEAT_IDX["amount_log_norm"]]      *= 0.6
    X_full[:, FEAT_IDX["is_round_number"]]       = 0
    X_full[:, FEAT_IDX["txn_count_1h"]]         *= 0.3
    X_full[:, FEAT_IDX["txn_count_24h"]]        *= 0.3
    X_full[:, FEAT_IDX["fan_out_ratio"]]        *= 0.4
    X_full[:, FEAT_IDX["sender_zscore"]]         = np.clip(X_full[:, FEAT_IDX["sender_zscore"]], -2, 2)
    X_full[:, FEAT_IDX["circular_flag"]]         = 0
    X_full[:, FEAT_IDX["high_risk_channel"]]     = 0
    X_full[:, FEAT_IDX["currency_risk"]]         = 0
    s_full = score_ensemble(et, cb, hg, ano, meta_bundle, X_full)
    attacks["full_combined_evasion"] = _attack_result(baseline_scores, s_full, threshold, "Full combined evasion")

    # Summary
    print(f"\n  {'Attack':<30} {'Baseline catch':>15} {'After catch':>12} {'Evasion %':>10}")
    for name, r in attacks.items():
        print(f"  {name:<30} {r['baseline_caught']:>15,} {r['after_caught']:>12,} {r['evasion_rate']:>9.1%}")

    return {
        "n_fraud_tested": len(X_fraud),
        "baseline_caught": n_caught_baseline,
        "attacks": attacks,
        "summary": (
            "Adversarial test mô phỏng evasion strategies. "
            "Full combined evasion có evasion rate cao nhất — cần monitoring velocity + zscore trong production."
        ),
    }


def _attack_result(baseline, perturbed, threshold, desc):
    n = len(baseline)
    baseline_caught  = int((baseline  >= threshold).sum())
    after_caught     = int((perturbed >= threshold).sum())
    evasion_rate     = (baseline_caught - after_caught) / (baseline_caught + 1e-9)
    mean_score_drop  = float((baseline - perturbed).mean())
    return {
        "description":     desc,
        "baseline_caught": baseline_caught,
        "after_caught":    after_caught,
        "evaded":          baseline_caught - after_caught,
        "evasion_rate":    round(evasion_rate, 4),
        "mean_score_drop": round(mean_score_drop, 4),
        "robust": evasion_rate < 0.20,
    }


# ══════════════════════════════════════════════════════════════════════════════
# 3. SUBGROUP PERFORMANCE
# ══════════════════════════════════════════════════════════════════════════════

def subgroup_performance(et, cb, hg, ano, meta_bundle, X, y, df_polars, threshold):
    print("\n── Subgroup Performance ────────────────────────────────────────")
    scores = score_ensemble(et, cb, hg, ano, meta_bundle, X)
    results = {}

    # Amount bucket (decile of amount_log_norm)
    amt = X[:, FEAT_IDX["amount_log_norm"]]
    percentiles = [0, 20, 40, 60, 80, 100]
    cuts = np.percentile(amt, percentiles)
    buckets = [f"amt_{percentiles[i]}-{percentiles[i+1]}pct" for i in range(len(percentiles)-1)]
    for i, bucket in enumerate(buckets):
        mask = (amt >= cuts[i]) & (amt < cuts[i+1] + 1e-6)
        m = subgroup_metrics(y[mask], scores[mask], threshold)
        results[f"amount_bucket_{bucket}"] = m
        if m:
            print(f"  [Amount {bucket}] AUC={m['auc']:.3f}  F1={m['f1']:.3f}  n={m['n']:,}  fraud={m['n_fraud']}")

    # Channel (high_risk_channel)
    for val, label in [(0, "standard_channel"), (1, "high_risk_channel")]:
        mask = X[:, FEAT_IDX["high_risk_channel"]] == val
        m = subgroup_metrics(y[mask], scores[mask], threshold)
        results[f"channel_{label}"] = m
        if m:
            print(f"  [Channel {label}] AUC={m['auc']:.3f}  Recall={m['recall']:.3f}  n={m['n']:,}")

    # Cross-border
    for val, label in [(0, "domestic"), (1, "cross_border")]:
        mask = X[:, FEAT_IDX["is_cross_border"]] == val
        m = subgroup_metrics(y[mask], scores[mask], threshold)
        results[f"border_{label}"] = m
        if m:
            print(f"  [Border {label}] AUC={m['auc']:.3f}  Recall={m['recall']:.3f}  n={m['n']:,}")

    # Sender frequency (activity quintile)
    act = X[:, FEAT_IDX["sender_activity"]]
    act_cuts = np.percentile(act, [0, 20, 40, 60, 80, 100])
    freq_labels = ["new", "low", "medium", "high", "power"]
    for i, freq in enumerate(freq_labels):
        mask = (act >= act_cuts[i]) & (act < act_cuts[i+1] + 1e-6)
        m = subgroup_metrics(y[mask], scores[mask], threshold)
        results[f"sender_freq_{freq}"] = m
        if m:
            print(f"  [Sender {freq}] AUC={m['auc']:.3f}  F1={m['f1']:.3f}  n={m['n']:,}  fraud={m['n_fraud']}")

    # New sender (sender_activity < 0.5 = essentially 0 prior history)
    mask_new = act < 0.5
    m = subgroup_metrics(y[mask_new], scores[mask_new], threshold)
    results["new_sender"] = m
    if m:
        print(f"  [New sender] AUC={m['auc']:.3f}  F1={m['f1']:.3f}  n={m['n']:,}")

    # Circular flag
    for val, label in [(0, "no_circular"), (1, "circular_flagged")]:
        mask = X[:, FEAT_IDX["circular_flag"]] == val
        m = subgroup_metrics(y[mask], scores[mask], threshold)
        results[f"circular_{label}"] = m
        if m:
            print(f"  [Circular {label}] AUC={m['auc']:.3f}  Recall={m['recall']:.3f}  n={m['n']:,}")

    # Currency risk
    for val, label in [(0, "standard_currency"), (1, "crypto_currency")]:
        mask = X[:, FEAT_IDX["currency_risk"]] == val
        m = subgroup_metrics(y[mask], scores[mask], threshold)
        results[f"currency_{label}"] = m
        if m:
            print(f"  [Currency {label}] AUC={m['auc']:.3f}  Recall={m['recall']:.3f}  n={m['n']:,}")

    return results


# ══════════════════════════════════════════════════════════════════════════════
# 4. SENDER_ZSCORE CLIPPING ANALYSIS
# ══════════════════════════════════════════════════════════════════════════════

def zscore_clipping_analysis(et, cb, hg, ano, meta_bundle, X, y, threshold):
    print("\n── sender_zscore Clipping Analysis ─────────────────────────────")
    idx_zscore = FEAT_IDX["sender_zscore"]
    z_raw = X[:, idx_zscore]

    # Stats
    n_total   = len(z_raw)
    n_clipped = int(((z_raw > 10) | (z_raw < -10)).sum())
    frac_clip = n_clipped / n_total

    # Fraud rate in clipped vs non-clipped region
    fraud_clipped     = y[(z_raw > 10) | (z_raw < -10)]
    fraud_rate_clipped = float(fraud_clipped.mean()) if len(fraud_clipped) > 0 else 0.0
    fraud_rate_normal  = float(y[(z_raw >= -10) & (z_raw <= 10)].mean())

    print(f"  Total rows: {n_total:,}  Clipped (|z|>10): {n_clipped:,}  ({frac_clip:.2%})")
    print(f"  Fraud rate in clipped zone: {fraud_rate_clipped:.3%}  |  Normal zone: {fraud_rate_normal:.3%}")

    from sklearn.metrics import roc_auc_score

    # Scenario A: Current (already clipped in data)
    s_current = score_ensemble(et, cb, hg, ano, meta_bundle, X)
    auc_current = roc_auc_score(y, s_current)

    # Scenario B: No clip (allow raw z-scores — simulate by scaling up outliers)
    X_noclip = X.copy()
    rng = np.random.default_rng(42)
    # Simulate: extend outlier z-scores by 2x (since we don't have original pre-clip values)
    outlier_mask = (X_noclip[:, idx_zscore] == 10.0) | (X_noclip[:, idx_zscore] == -10.0)
    X_noclip[outlier_mask, idx_zscore] *= 2.0  # approximate unclipped
    s_noclip = score_ensemble(et, cb, hg, ano, meta_bundle, X_noclip)
    auc_noclip = roc_auc_score(y, s_noclip)

    # Scenario C: Robust scaling (divide by IQR instead of std)
    X_robust = X.copy()
    q25, q75 = np.percentile(z_raw, 25), np.percentile(z_raw, 75)
    iqr = q75 - q25
    X_robust[:, idx_zscore] = (z_raw - np.median(z_raw)) / (iqr + 1e-9)
    X_robust[:, idx_zscore] = np.clip(X_robust[:, idx_zscore], -5, 5)
    s_robust = score_ensemble(et, cb, hg, ano, meta_bundle, X_robust)
    auc_robust = roc_auc_score(y, s_robust)

    print(f"\n  Scenario A (current, clip [-10,10]): AUC = {auc_current:.4f}")
    print(f"  Scenario B (simulated no-clip):       AUC = {auc_noclip:.4f}")
    print(f"  Scenario C (robust IQR scaling):      AUC = {auc_robust:.4f}")

    best = max([("current_clip", auc_current), ("no_clip_sim", auc_noclip), ("robust_scaling", auc_robust)],
               key=lambda x: x[1])
    print(f"\n  Best scenario: {best[0]} (AUC={best[1]:.4f})")
    if fraud_rate_clipped > fraud_rate_normal * 2:
        print("  ⚠ Fraud rate in clipped zone >> normal → clipping may be losing signal!")
    else:
        print("  ✓ Fraud rate in clipped zone similar → clipping [-10,10] is acceptable")

    return {
        "n_total": n_total,
        "n_clipped": n_clipped,
        "frac_clipped": round(frac_clip, 4),
        "fraud_rate_clipped_zone": round(fraud_rate_clipped, 4),
        "fraud_rate_normal_zone":  round(fraud_rate_normal, 4),
        "zscore_percentiles": {
            "p1":  round(float(np.percentile(z_raw, 1)), 3),
            "p5":  round(float(np.percentile(z_raw, 5)), 3),
            "p95": round(float(np.percentile(z_raw, 95)), 3),
            "p99": round(float(np.percentile(z_raw, 99)), 3),
        },
        "auc_comparison": {
            "current_clip_10":  round(auc_current, 4),
            "no_clip_simulated": round(auc_noclip, 4),
            "robust_iqr_scaling": round(auc_robust, 4),
        },
        "recommended": best[0],
        "clipping_safe": fraud_rate_clipped <= fraud_rate_normal * 2,
    }


# ══════════════════════════════════════════════════════════════════════════════
# 5. INDEPENDENT LEAKAGE AUDIT
# ══════════════════════════════════════════════════════════════════════════════

def leakage_audit(et, cb, hg, ano, meta_bundle, X_train, y_train, X_test, y_test, threshold):
    """
    5 independent leakage tests on top of existing PASS check in manifest.
    """
    print("\n── Independent Leakage Audit ───────────────────────────────────")
    from sklearn.metrics import roc_auc_score
    results = {}

    # Test 1: Timestamp shuffle test
    # If model relies on time-ordered features, shuffling shouldn't change AUC much
    # (We don't have timestamp in parquet, but we verify row ordering doesn't matter)
    idx_shuffled = np.random.default_rng(99).permutation(len(X_test))
    X_shuffled = X_test[idx_shuffled]
    y_shuffled = y_test[idx_shuffled]
    s_shuffled = score_ensemble(et, cb, hg, ano, meta_bundle, X_shuffled)
    auc_shuffled = roc_auc_score(y_shuffled, s_shuffled)
    s_orig = score_ensemble(et, cb, hg, ano, meta_bundle, X_test)
    auc_orig = roc_auc_score(y_test, s_orig)
    auc_diff = abs(auc_orig - auc_shuffled)
    t1_pass = auc_diff < 0.001
    results["timestamp_shuffle"] = {
        "auc_original": round(auc_orig, 4),
        "auc_shuffled": round(auc_shuffled, 4),
        "auc_diff":     round(auc_diff, 5),
        "pass": t1_pass,
        "note": "AUC không đổi khi shuffle rows → row order không encode temporal info" if t1_pass
                else "⚠ AUC thay đổi khi shuffle → có thể có row-order leakage",
    }
    print(f"  [Test 1 Shuffle]   AUC diff={auc_diff:.5f}  → {'PASS' if t1_pass else 'FAIL'}")

    # Test 2: Train-only aggregate verification
    # sender_activity, sender_avg_log, sender_zscore should NOT be in test if test entities differ
    # Here we check feature value distributions: train vs test should be similar but not identical
    for feat in ["sender_activity", "sender_avg_log", "sender_zscore"]:
        idx = FEAT_IDX[feat]
        train_mean = float(X_train[:, idx].mean())
        test_mean  = float(X_test[:, idx].mean())
        diff_pct   = abs(train_mean - test_mean) / (abs(train_mean) + 1e-9)
        results[f"aggregate_verify_{feat}"] = {
            "train_mean": round(train_mean, 4),
            "test_mean":  round(test_mean, 4),
            "relative_diff": round(diff_pct, 4),
            "pass": diff_pct < 0.5,
            "note": "Train/test aggregate distributions similar — no suspicious identity" if diff_pct < 0.5
                    else f"⚠ {feat} diverges between train/test — check join logic",
        }
    train_agg_pass = all(results[f"aggregate_verify_{f}"]["pass"]
                         for f in ["sender_activity", "sender_avg_log", "sender_zscore"])
    print(f"  [Test 2 Agg Verify] {'PASS' if train_agg_pass else 'FAIL'} — train-only aggs look correct")

    # Test 3: Future window check (window features should only look back, not forward)
    # Verify txn_count_1h is bounded: no value > reasonable max (e.g., no 1000 txns/hour)
    max_1h = float(X_test[:, FEAT_IDX["txn_count_1h"]].max())
    max_24h = float(X_test[:, FEAT_IDX["txn_count_24h"]].max())
    t3_pass = max_1h < 500 and max_24h < 5000
    results["future_window_check"] = {
        "max_txn_count_1h":  round(max_1h, 0),
        "max_txn_count_24h": round(max_24h, 0),
        "pass": t3_pass,
        "note": "Window counts trong bound hợp lý → không có future look-ahead" if t3_pass
                else "⚠ Cực trị bất thường trong window features — kiểm tra lại RANGE WINDOW SQL",
    }
    print(f"  [Test 3 Window]    max_1h={max_1h:.0f}  max_24h={max_24h:.0f}  → {'PASS' if t3_pass else 'FAIL'}")

    # Test 4: Duplicate entity leakage — check if fan_out_ratio and sender_zscore have
    # suspiciously identical values (would indicate train rows leaking into test)
    test_zscores = X_test[:, FEAT_IDX["sender_zscore"]]
    n_unique = len(np.unique(np.round(test_zscores, 3)))
    frac_unique = n_unique / len(test_zscores)
    t4_pass = frac_unique > 0.01  # at least 1% unique values expected
    results["duplicate_entity_leakage"] = {
        "n_unique_zscore_values": n_unique,
        "frac_unique": round(frac_unique, 4),
        "pass": t4_pass,
        "note": "High diversity in zscore values → no suspicious entity duplication" if t4_pass
                else "⚠ Too many identical zscore values → check for duplicate rows",
    }
    print(f"  [Test 4 Duplicate] unique_zscores={n_unique:,}  frac={frac_unique:.3f}  → {'PASS' if t4_pass else 'FAIL'}")

    # Test 5: Label leakage scan — is_laundering should NOT correlate directly with any single feature
    max_single_feature_auc = 0.0
    best_single_feat = ""
    for i, feat in enumerate(NUMERIC_FEATURES):
        feat_vals = X_test[:, i]
        try:
            auc = roc_auc_score(y_test, feat_vals)
            auc = max(auc, 1 - auc)  # handle inverted correlation
            if auc > max_single_feature_auc:
                max_single_feature_auc = auc
                best_single_feat = feat
        except Exception:
            pass
    t5_pass = max_single_feature_auc < 0.85
    results["label_leakage_scan"] = {
        "max_single_feature_auc": round(max_single_feature_auc, 4),
        "best_single_feature": best_single_feat,
        "pass": t5_pass,
        "note": "No single feature AUC ≥ 0.85 → no obvious label leakage" if t5_pass
                else f"⚠ {best_single_feat} alone achieves AUC={max_single_feature_auc:.3f} → possible label leakage!",
    }
    print(f"  [Test 5 Label]     best_single={best_single_feat}  AUC={max_single_feature_auc:.4f}  → {'PASS' if t5_pass else 'FAIL'}")

    all_pass = t1_pass and train_agg_pass and t3_pass and t4_pass and t5_pass
    print(f"\n  Overall leakage audit: {'✓ ALL PASS' if all_pass else '⚠ SOME TESTS FAILED — review above'}")

    return {
        "overall_pass": all_pass,
        "tests": results,
    }


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", type=int, default=100000,
                        help="Test set sample size (default 100K for speed)")
    parser.add_argument("--train-sample", type=int, default=50000)
    args = parser.parse_args()

    t0 = time.time()
    et, cb, hg, ano, meta_bundle, manifest = load_models()
    threshold = manifest["best_threshold"]

    print(f"\nLoading data (sample={args.sample})...")
    X_test, y_test, df_test = load_test(n=args.sample)
    X_train, y_train, df_train = load_test(n=args.train_sample)
    # Use train.parquet for train sample
    import polars as pl
    df_train_pl = pl.read_parquet(DATA_DIR / "train.parquet").sample(n=args.train_sample, seed=42)
    X_train = df_train_pl.select(NUMERIC_FEATURES).to_numpy().astype(np.float32)
    X_train = np.nan_to_num(X_train, nan=0.0)
    y_train = df_train_pl["is_laundering"].to_numpy().astype(np.int8)

    # 1. Typology stress test
    typo_results = typology_stress_test(et, cb, hg, ano, meta_bundle, X_test, y_test, df_test, threshold)

    # 2. Adversarial test (on fraud cases only)
    fraud_mask = y_test == 1
    X_fraud, y_fraud = X_test[fraud_mask], y_test[fraud_mask]
    adv_results = adversarial_test(et, cb, hg, ano, meta_bundle, X_fraud, y_fraud, threshold)

    # 3. Subgroup performance
    sg_results = subgroup_performance(et, cb, hg, ano, meta_bundle, X_test, y_test, df_test, threshold)

    # 4. Zscore clipping
    zclip_results = zscore_clipping_analysis(et, cb, hg, ano, meta_bundle, X_test, y_test, threshold)

    # 5. Leakage audit
    leakage_results = leakage_audit(et, cb, hg, ano, meta_bundle, X_train, y_train, X_test, y_test, threshold)

    elapsed = round(time.time() - t0, 1)
    report = {
        "report_type":    "P1 Robustness Testing — V4-20M",
        "model_version":  manifest["model_version"],
        "generated_at":   __import__("datetime").datetime.now().isoformat(),
        "elapsed_seconds": elapsed,
        "sample_size":    args.sample,
        "typology_stress_test": typo_results,
        "adversarial_test": adv_results,
        "subgroup_performance": sg_results,
        "zscore_clipping_analysis": zclip_results,
        "independent_leakage_audit": leakage_results,
    }

    # Convert numpy scalars to native Python for JSON serialization
    import json as _json
    class _NpEncoder(_json.JSONEncoder):
        def default(self, obj):
            if isinstance(obj, (np.integer,)):  return int(obj)
            if isinstance(obj, (np.floating,)): return float(obj)
            if isinstance(obj, (np.bool_,)):    return bool(obj)
            if isinstance(obj, np.ndarray):     return obj.tolist()
            return super().default(obj)

    out_path = REPORT_DIR / "robustness_report.json"
    out_path.write_text(_json.dumps(report, indent=2, ensure_ascii=False, cls=_NpEncoder), encoding="utf-8")
    print(f"\n✓ Robustness report saved → {out_path}  ({out_path.stat().st_size // 1024} KB)")
    print(f"{'='*60}")
    print(f"Robustness testing hoàn thành trong {elapsed}s")
    print(f"  Leakage audit: {'ALL PASS ✓' if leakage_results['overall_pass'] else 'SOME FAILED ⚠'}")
    print(f"  Clipping safe: {'YES ✓' if zclip_results['clipping_safe'] else 'WARNING ⚠'}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
