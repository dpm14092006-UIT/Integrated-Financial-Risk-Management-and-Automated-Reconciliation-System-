"""
monitoring_v4_20m.py  ─  Production Monitoring & Operations for V4-20M
=======================================================================
  1. PSI (Population Stability Index) per feature
  2. Score drift statistics (mean, p90, p95, p99)
  3. Alert volume per tier
  4. Latency benchmarking (P50/P95/P99)
  5. Feedback loop spec
  6. Rollback / circuit breaker plan
  7. Saves monitoring_report.json + monitoring_config.json (dùng bởi production)

Usage:
  cd erp-psp
  .venv/bin/python ai-engine/scripts/monitoring_v4_20m.py
"""

from __future__ import annotations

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

TXN_PER_DAY = 100_000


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


def load_split(name, n=None):
    import polars as pl
    df = pl.read_parquet(DATA_DIR / f"{name}.parquet")
    if n:
        df = df.sample(n=min(n, len(df)), seed=42)
    X = df.select(NUMERIC_FEATURES).to_numpy().astype(np.float32)
    X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)
    y = df["is_laundering"].to_numpy().astype(np.int8)
    return X, y


def score_ensemble(et, cb, hg, ano, meta_bundle, X):
    feats = [et.predict_proba(X)[:, 1], cb.predict_proba(X)[:, 1], hg.predict_proba(X)[:, 1]]
    ano_raw  = -ano.decision_function(X)
    ano_norm = (ano_raw - ano_raw.min()) / (np.ptp(ano_raw) + 1e-9)
    feats.append(ano_norm)
    X_meta   = np.column_stack(feats)
    X_meta_s = meta_bundle["scaler"].transform(X_meta)
    return meta_bundle["meta"].predict_proba(X_meta_s)[:, 1]


# ══════════════════════════════════════════════════════════════════════════════
# 1. PSI — Population Stability Index
# ══════════════════════════════════════════════════════════════════════════════

def compute_psi(expected: np.ndarray, actual: np.ndarray, buckets: int = 10) -> float:
    """PSI = Σ (actual% - expected%) * ln(actual% / expected%)"""
    eps = 1e-6
    # Determine bucket edges from expected
    percentiles = np.linspace(0, 100, buckets + 1)
    edges = np.percentile(expected, percentiles)
    edges[0] -= eps; edges[-1] += eps

    exp_counts = np.histogram(expected, bins=edges)[0].astype(float)
    act_counts = np.histogram(actual,   bins=edges)[0].astype(float)

    exp_pct = exp_counts / (exp_counts.sum() + eps)
    act_pct = act_counts / (act_counts.sum() + eps)
    exp_pct = np.clip(exp_pct, eps, None)
    act_pct = np.clip(act_pct, eps, None)

    psi = float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))
    return round(psi, 5)


def psi_analysis(X_train, X_test):
    print("\n── PSI Analysis (train → test) ─────────────────────────────────")
    results = {}
    for i, feat in enumerate(NUMERIC_FEATURES):
        psi = compute_psi(X_train[:, i], X_test[:, i])
        status = "stable" if psi < 0.1 else ("warning" if psi < 0.25 else "drift_critical")
        results[feat] = {"psi": psi, "status": status}
        emoji = "✓" if status == "stable" else ("⚠" if status == "warning" else "🚨")
        print(f"  {emoji} {feat:<28} PSI={psi:.4f}  [{status}]")

    n_stable   = sum(1 for v in results.values() if v["status"] == "stable")
    n_warning  = sum(1 for v in results.values() if v["status"] == "warning")
    n_critical = sum(1 for v in results.values() if v["status"] == "drift_critical")
    print(f"\n  Summary: {n_stable} stable / {n_warning} warning / {n_critical} critical")

    return results


# ══════════════════════════════════════════════════════════════════════════════
# 2. SCORE DRIFT STATS (baseline từ test set)
# ══════════════════════════════════════════════════════════════════════════════

def score_drift_stats(scores, y):
    print("\n── Score Drift Statistics (baseline) ──────────────────────────")
    stats = {
        "mean":  round(float(scores.mean()), 4),
        "std":   round(float(scores.std()),  4),
        "p25":   round(float(np.percentile(scores, 25)), 4),
        "p50":   round(float(np.percentile(scores, 50)), 4),
        "p75":   round(float(np.percentile(scores, 75)), 4),
        "p90":   round(float(np.percentile(scores, 90)), 4),
        "p95":   round(float(np.percentile(scores, 95)), 4),
        "p99":   round(float(np.percentile(scores, 99)), 4),
        "p999":  round(float(np.percentile(scores, 99.9)), 4),
        "fraud_mean_score": round(float(scores[y == 1].mean()), 4),
        "legit_mean_score": round(float(scores[y == 0].mean()), 4),
        "score_gap": round(float(scores[y == 1].mean() - scores[y == 0].mean()), 4),
    }

    # Define alert thresholds for production monitoring
    stats["drift_alert_thresholds"] = {
        "p99_warn_if_above":    round(stats["p99"] * 1.20, 4),
        "mean_warn_if_above":   round(stats["mean"] * 1.30, 4),
        "mean_warn_if_below":   round(stats["mean"] * 0.70, 4),
        "score_gap_min":        round(stats["score_gap"] * 0.70, 4),
    }

    # Alert volume baseline per tier
    scale = TXN_PER_DAY / len(scores)
    tier_volume = {}
    for tier, (lo, hi) in TIERS.items():
        count = int(((scores >= lo) & (scores < hi)).sum())
        daily = int(count * scale)
        tier_volume[tier] = {"test_count": count, "daily_estimate": daily}
    stats["alert_volume_baseline"] = tier_volume

    print(f"  mean={stats['mean']}  p90={stats['p90']}  p95={stats['p95']}  p99={stats['p99']}")
    print(f"  fraud_mean={stats['fraud_mean_score']}  legit_mean={stats['legit_mean_score']}  gap={stats['score_gap']}")
    print(f"  Daily alert estimates: " + "  ".join(f"{t}={v['daily_estimate']}" for t, v in tier_volume.items()))

    return stats


# ══════════════════════════════════════════════════════════════════════════════
# 3. LATENCY BENCHMARKING
# ══════════════════════════════════════════════════════════════════════════════

def latency_benchmark(et, cb, hg, ano, meta_bundle, X_sample, n_warmup=5, n_measure=100):
    print("\n── Latency Benchmarking ────────────────────────────────────────")
    # Single transaction latency
    single_latencies = []
    row = X_sample[:1]

    for _ in range(n_warmup):
        score_ensemble(et, cb, hg, ano, meta_bundle, row)

    for _ in range(n_measure):
        t = time.perf_counter()
        score_ensemble(et, cb, hg, ano, meta_bundle, row)
        single_latencies.append((time.perf_counter() - t) * 1000)

    # Batch latency (100 transactions)
    batch = X_sample[:min(100, len(X_sample))]
    batch_latencies = []
    for _ in range(20):
        t = time.perf_counter()
        score_ensemble(et, cb, hg, ano, meta_bundle, batch)
        batch_latencies.append((time.perf_counter() - t) * 1000)

    single = {
        "p50_ms":  round(float(np.percentile(single_latencies, 50)), 2),
        "p95_ms":  round(float(np.percentile(single_latencies, 95)), 2),
        "p99_ms":  round(float(np.percentile(single_latencies, 99)), 2),
        "mean_ms": round(float(np.mean(single_latencies)), 2),
    }
    batch_100 = {
        "p50_ms":  round(float(np.percentile(batch_latencies, 50)), 2),
        "p95_ms":  round(float(np.percentile(batch_latencies, 95)), 2),
        "p99_ms":  round(float(np.percentile(batch_latencies, 99)), 2),
        "mean_ms": round(float(np.mean(batch_latencies)), 2),
    }

    tps_single = round(1000 / single["mean_ms"], 0)

    print(f"  Single txn: P50={single['p50_ms']}ms  P95={single['p95_ms']}ms  P99={single['p99_ms']}ms")
    print(f"  Batch 100:  P50={batch_100['p50_ms']}ms  P95={batch_100['p95_ms']}ms  P99={batch_100['p99_ms']}ms")
    print(f"  Est. throughput: {tps_single:.0f} txn/sec (single-threaded)")

    sla_ok = single["p99_ms"] < 500
    print(f"  P99 < 500ms SLA: {'✓ PASS' if sla_ok else '⚠ FAIL — consider batch scoring'}")

    return {
        "single_transaction": single,
        "batch_100_transactions": batch_100,
        "estimated_throughput_tps": tps_single,
        "sla_p99_500ms": sla_ok,
        "note": "Latency tính không bao gồm feature engineering pipeline — thêm ~5-20ms cho DuckDB/SQL features",
    }


# ══════════════════════════════════════════════════════════════════════════════
# 4. FEEDBACK LOOP SPEC
# ══════════════════════════════════════════════════════════════════════════════

def feedback_loop_spec():
    return {
        "purpose": "Cho phép compliance officer đánh dấu kết quả alert để cải thiện model",
        "feedback_labels": {
            "confirmed_fraud":       "Alert đúng — đây là fraud thật. Dùng làm positive training example.",
            "false_alert":           "Alert sai — đây là legit. Dùng làm hard negative example.",
            "needs_investigation":   "Chưa rõ — escalate lên team AML.",
            "unknown":               "Không đủ thông tin để kết luận.",
        },
        "data_flow": [
            "1. Compliance officer review alert trong dashboard",
            "2. Chọn feedback label (confirmed_fraud / false_alert / needs_investigation / unknown)",
            "3. Hệ thống lưu: {txn_id, model_version, score, feedback_label, reviewer_id, timestamp}",
            "4. Quality check: chỉ confirmed cases được đưa vào retraining data",
            "5. Monthly batch: aggregate labeled cases, merge vào training pipeline",
            "6. Retrain trigger nếu đủ N new labeled examples hoặc PSI > 0.25",
        ],
        "quality_gates": {
            "min_labels_before_retrain": 1000,
            "reviewer_agreement_threshold": 0.8,
            "fraud_label_audit": "Random 10% confirmed_fraud được senior review",
        },
        "storage_schema": {
            "transaction_id": "string",
            "model_version": "string",
            "feature_version": "string",
            "score": "float",
            "risk_tier": "string",
            "feedback_label": "string (confirmed_fraud|false_alert|needs_investigation|unknown)",
            "reviewer_id": "string",
            "review_timestamp": "ISO8601",
            "notes": "string|null",
        },
        "retrain_policy": {
            "scheduled": "Mỗi 3-6 tháng với full pipeline rerun",
            "trigger_based": "PSI > 0.25 trên bất kỳ feature nào, hoặc precision giảm > 10%",
            "approval": "Cần sign-off từ Head of AML và Risk Officer trước khi deploy",
        },
    }


# ══════════════════════════════════════════════════════════════════════════════
# 5. ROLLBACK & CIRCUIT BREAKER PLAN
# ══════════════════════════════════════════════════════════════════════════════

def rollback_plan():
    return {
        "fallback_hierarchy": [
            {
                "level": 1,
                "name": "Rule-based safety layer",
                "when": "Model service down hoặc feature pipeline failure",
                "action": "Dùng rule-based: amount > P95 + crypto channel + circular flag → block",
                "note": "Không cần model, chạy in-memory, latency < 1ms",
            },
            {
                "level": 2,
                "name": "Previous stable V4-20M checkpoint",
                "when": "Model drift detected hoặc accuracy degradation",
                "action": "Load từ models/20m/checkpoints/ — bản train stable trước",
                "note": "Rollback trong vòng 5 phút, không cần retrain",
            },
            {
                "level": 3,
                "name": "Manual review mode",
                "when": "Không thể auto-decide",
                "action": "Flag tất cả MEDIUM+ cho manual review, không auto-block",
                "note": "Conservative mode: tăng FP nhưng giảm FN risk",
            },
            {
                "level": 4,
                "name": "Circuit breaker",
                "when": "Alert volume tăng bất thường (>3x baseline)",
                "action": "Tạm raise threshold lên 0.99 (chỉ CRITICAL được alert)",
                "note": "Giảm alert flood, tránh analyst burnout",
            },
        ],
        "circuit_breaker_rules": {
            "alert_volume_3x": {
                "trigger": "alert/hour > 3x baseline trong 2 giờ liên tiếp",
                "action": "Raise threshold to 0.99, notify engineering",
                "auto_resolve": "Khi alert/hour về < 2x baseline trong 1 giờ",
            },
            "missing_feature_high": {
                "trigger": "missing_feature_rate > 5%",
                "action": "Switch to default-safe feature handling (COALESCE→0), alert ops",
                "auto_resolve": "Khi feature pipeline ổn định",
            },
            "latency_sla_breach": {
                "trigger": "P99 latency > 500ms trong 10 phút",
                "action": "Switch sang batch scoring (async), notify engineering",
                "auto_resolve": "Khi latency P99 < 300ms trong 5 phút",
            },
            "precision_drop": {
                "trigger": "Rolling precision (7-day) giảm > 15% so với baseline",
                "action": "Disable auto-block, giữ manual review; trigger retrain review",
                "auto_resolve": "Sau khi retrain và validate",
            },
            "strong_drift": {
                "trigger": "PSI > 0.25 trên ≥ 3 features",
                "action": "Notify team, schedule retrain, optionally raise threshold",
                "auto_resolve": "Sau khi retrain với fresh data",
            },
        },
        "rollback_steps": [
            "1. Detect trigger (monitoring dashboard hoặc alert)",
            "2. Notify: engineering + AML team via Slack/email",
            "3. Execute fallback action theo level",
            "4. Log: {timestamp, trigger, action, operator_id}",
            "5. Monitor: xác nhận alert volume/latency ổn định",
            "6. Root cause analysis trong 24h",
            "7. Fix + test + deploy + sign-off trước khi revert fallback",
        ],
    }


# ══════════════════════════════════════════════════════════════════════════════
# 6. MONITORING CONFIG (dùng bởi production service)
# ══════════════════════════════════════════════════════════════════════════════

def build_monitoring_config(score_stats: dict, psi_results: dict) -> dict:
    return {
        "model_version":  "ibm-v4.0",
        "generated_at":   __import__("datetime").datetime.now().isoformat(),
        "score_baseline": {
            "mean":  score_stats["mean"],
            "p90":   score_stats["p90"],
            "p95":   score_stats["p95"],
            "p99":   score_stats["p99"],
        },
        "drift_alerts": score_stats["drift_alert_thresholds"],
        "psi_baseline": {f: v["psi"] for f, v in psi_results.items()},
        "psi_thresholds": {"warning": 0.10, "critical": 0.25},
        "alert_volume_baseline": score_stats["alert_volume_baseline"],
        "tier_thresholds": {
            "CRITICAL": 0.99,
            "HIGH":     0.95,
            "MEDIUM":   0.85,
            "LOW":      0.00,
        },
        "recheck_interval_minutes": 60,
        "features_monitored": NUMERIC_FEATURES,
    }


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    t0 = time.time()
    et, cb, hg, ano, meta_bundle, manifest = load_models()

    print("\nLoading data...")
    X_train, y_train = load_split("train", n=50000)
    X_test,  y_test  = load_split("test",  n=50000)

    # Score test set
    print("Scoring test set...")
    scores = score_ensemble(et, cb, hg, ano, meta_bundle, X_test)

    # 1. PSI
    psi_results = psi_analysis(X_train, X_test)

    # 2. Score drift
    score_stats = score_drift_stats(scores, y_test)

    # 3. Latency
    lat_results = latency_benchmark(et, cb, hg, ano, meta_bundle, X_test[:200])

    # 4. Feedback loop spec
    feedback = feedback_loop_spec()

    # 5. Rollback plan
    rollback = rollback_plan()

    # 6. Monitoring config
    mon_config = build_monitoring_config(score_stats, psi_results)

    elapsed = round(time.time() - t0, 1)
    report = {
        "report_type":    "Production Monitoring & Operations — V4-20M",
        "model_version":  manifest["model_version"],
        "generated_at":   __import__("datetime").datetime.now().isoformat(),
        "elapsed_seconds": elapsed,
        "psi_analysis":   psi_results,
        "score_drift_baseline": score_stats,
        "latency_benchmark": lat_results,
        "feedback_loop": feedback,
        "rollback_circuit_breaker": rollback,
    }

    out_path = REPORT_DIR / "monitoring_report.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n✓ Monitoring report saved → {out_path}  ({out_path.stat().st_size // 1024} KB)")

    cfg_path = MODELS_DIR / "monitoring_config.json"
    cfg_path.write_text(json.dumps(mon_config, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"✓ Monitoring config saved → {cfg_path}")

    print(f"\n{'='*60}")
    print(f"Monitoring setup hoàn thành trong {elapsed}s")
    n_warn  = sum(1 for v in psi_results.values() if v["status"] == "warning")
    n_crit  = sum(1 for v in psi_results.values() if v["status"] == "drift_critical")
    print(f"  PSI: {18-n_warn-n_crit} stable / {n_warn} warning / {n_crit} critical")
    print(f"  Latency P99: {lat_results['single_transaction']['p99_ms']}ms  SLA: {'OK ✓' if lat_results['sla_p99_500ms'] else 'BREACH ⚠'}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
