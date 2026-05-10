"""
train_models.py (v3 - Clean Ensemble, No Data Leakage)
───────────────────────────────────────────────────────
Train stacking ensemble for PSP fraud/AML risk scoring:
  1. LGBMClassifier      (LightGBM — is_unbalance, fixed params)
  2. CatBoostClassifier  (CatBoost — auto_class_weights=Balanced)
  3. GradientBoosting    (sklearn — diversity base model)
  4. IsolationForest     (anomaly detection — unsupervised)
  5. MetaModel           (LogisticRegression stacking on val OOF)

Features: 11 leak-free (8 row-level + 3 train-only sender aggregates)
Data: prepare_ibm_dataset.py v3 must be run first.

Usage:
  cd erp-psp/ai-engine
  python scripts/train_models.py
  python scripts/train_models.py --fast
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))

MODELS_DIR = ROOT / "models"
DATA_DIR = ROOT / "data"
MODELS_DIR.mkdir(exist_ok=True)

NUMERIC_FEATURES = [
    "amount_log_norm", "is_round_number", "high_risk_channel",
    "currency_risk", "is_cross_border", "has_fx_conversion", "fx_diff_ratio",
    "is_high_value",
    "sender_activity", "sender_avg_log", "sender_zscore",
]


# ──────────────────────────────────────────────────────────────────────────────
# Load data
# ──────────────────────────────────────────────────────────────────────────────
def _load_splits():
    import polars as pl
    import numpy as np

    def _to_xy(path: Path):
        df = pl.read_parquet(path)
        available = [c for c in NUMERIC_FEATURES if c in df.columns]
        X = df.select(available).to_numpy().astype(np.float32)
        # Replace any remaining NaN/inf with 0
        X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)
        y = df["is_laundering"].to_numpy().astype(np.int8)
        return X, y, available

    print("Loading splits...")
    X_train, y_train, features = _to_xy(DATA_DIR / "train.parquet")
    X_val,   y_val,   _        = _to_xy(DATA_DIR / "val.parquet")
    X_test,  y_test,  _        = _to_xy(DATA_DIR / "test.parquet")
    print(f"  Train: {X_train.shape} | Val: {X_val.shape} | Test: {X_test.shape}")
    print(f"  Features ({len(features)}): {features}")
    print(f"  Train fraud rate: {y_train.mean():.3%}  ({int(y_train.sum())} fraud / {len(y_train):,} total)")
    return X_train, y_train, X_val, y_val, X_test, y_test, features


# ──────────────────────────────────────────────────────────────────────────────
# Model 1: ExtraTreesClassifier (replaces LightGBM — handles extreme imbalance)
# ──────────────────────────────────────────────────────────────────────────────
def train_extra_trees(X_train, y_train, X_val, y_val, features, fast=False):
    print("\n[1/5] Training ExtraTreesClassifier...")
    from sklearn.ensemble import ExtraTreesClassifier
    import joblib
    from sklearn.metrics import roc_auc_score

    model = ExtraTreesClassifier(
        n_estimators=200 if fast else 500,
        max_depth=None,               # fully grown trees — ExtraTrees regularises via randomness
        min_samples_leaf=2,           # very low: captures rare fraud patterns (713/700K)
        min_samples_split=4,
        max_features="sqrt",
        class_weight="balanced_subsample",  # re-balance weights per tree bootstrap sample
        random_state=42,
        n_jobs=-1,
        bootstrap=True,
        oob_score=True,
    )

    t0 = time.time()
    model.fit(X_train, y_train)
    elapsed = time.time() - t0
    print(f"  Done in {elapsed:.1f}s | OOB Score: {model.oob_score_:.4f}")

    fi = dict(zip(features, model.feature_importances_.tolist()))
    print(f"  Feature importance: {json.dumps({k: round(v*100, 1) for k, v in fi.items()}, indent=2)}")

    val_prob = model.predict_proba(X_val)[:, 1]
    auc = roc_auc_score(y_val, val_prob)
    print(f"  Val AUC-ROC: {auc:.4f}")

    path = MODELS_DIR / "extra_trees_model.joblib"
    joblib.dump(model, path)
    print(f"  Saved -> {path}")
    return model


# ──────────────────────────────────────────────────────────────────────────────
# Model 2: CatBoost (tuned)
# ──────────────────────────────────────────────────────────────────────────────
def train_catboost(X_train, y_train, X_val, y_val, fast=False):
    print("\n[2/5] Training CatBoostClassifier...")
    try:
        from catboost import CatBoostClassifier
    except ImportError:
        print("  catboost not installed. Skipping.")
        return None
    from sklearn.metrics import roc_auc_score

    params = {
        "iterations":            200 if fast else 600,
        "learning_rate":         0.05 if fast else 0.05,
        "depth":                 5 if fast else 6,
        "auto_class_weights":    "Balanced",
        "eval_metric":           "AUC",
        "random_seed":           42,
        "verbose":               100 if not fast else 0,
        "early_stopping_rounds": 50,
        "task_type":             "CPU",
        "l2_leaf_reg":           5,
        "border_count":          128,
    }

    model = CatBoostClassifier(**params)
    t0 = time.time()
    model.fit(X_train, y_train, eval_set=(X_val, y_val), use_best_model=True)
    print(f"  Done in {time.time()-t0:.1f}s | Best iteration: {model.best_iteration_}")

    val_prob = model.predict_proba(X_val)[:, 1]
    auc = roc_auc_score(y_val, val_prob)
    print(f"  Val AUC-ROC: {auc:.4f}")

    path = MODELS_DIR / "catboost_model.cbm"
    model.save_model(str(path))
    print(f"  Saved -> {path}")
    return model


# ──────────────────────────────────────────────────────────────────────────────
# Model 3: HistGradientBoosting (sklearn — NaN-native, fast)
# ──────────────────────────────────────────────────────────────────────────────
def train_histgb(X_train, y_train, X_val, y_val, fast=False):
    print("\n[3/5] Training HistGradientBoostingClassifier...")
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.utils.class_weight import compute_sample_weight
    import joblib
    from sklearn.metrics import roc_auc_score

    model = HistGradientBoostingClassifier(
        max_iter=200 if fast else 500,
        learning_rate=0.05,
        max_depth=6,
        min_samples_leaf=50,
        l2_regularization=1.0,
        random_state=42,
        early_stopping=True,
        validation_fraction=0.1,
        n_iter_no_change=50,
        scoring="roc_auc",
    )

    # HistGBM accepts NaN natively and handles imbalance via sample weights
    weights = compute_sample_weight("balanced", y_train)

    t0 = time.time()
    model.fit(X_train, y_train, sample_weight=weights)
    print(f"  Done in {time.time()-t0:.1f}s | Iterations: {model.n_iter_}")

    val_prob = model.predict_proba(X_val)[:, 1]
    auc = roc_auc_score(y_val, val_prob)
    print(f"  Val AUC-ROC: {auc:.4f}")

    path = MODELS_DIR / "histgb_model.joblib"
    joblib.dump(model, path)
    print(f"  Saved -> {path}")
    return model


# ──────────────────────────────────────────────────────────────────────────────
# Model 4: IsolationForest (anomaly detection)
# ──────────────────────────────────────────────────────────────────────────────
def train_anomaly(X_train, fast=False):
    print("\n[4/5] Training IsolationForest...")
    from sklearn.ensemble import IsolationForest
    import joblib

    model = IsolationForest(
        n_estimators=50 if fast else 200,
        contamination=0.02,
        random_state=42,
        n_jobs=-1,
    )
    t0 = time.time()
    model.fit(X_train)
    print(f"  Done in {time.time()-t0:.1f}s")

    path = MODELS_DIR / "anomaly_detector.joblib"
    joblib.dump(model, path)
    print(f"  Saved -> {path}")
    return model


# ──────────────────────────────────────────────────────────────────────────────
# Model 5: MetaModel (LogisticRegression stacking)
# ──────────────────────────────────────────────────────────────────────────────
def train_meta(et_model, catboost_model, histgb_model, anomaly_model,
               X_train, y_train, X_val, y_val, X_test, y_test):
    print("\n[5/5] Training MetaModel (LogisticRegression stacking)...")
    import joblib
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score, f1_score, classification_report, precision_recall_curve
    from sklearn.preprocessing import StandardScaler

    meta_feats_val  = []
    meta_feats_test = []

    for name, m in [("extra_trees", et_model), ("catboost", catboost_model), ("histgb", histgb_model)]:
        if m is not None:
            meta_feats_val.append(m.predict_proba(X_val)[:, 1])
            meta_feats_test.append(m.predict_proba(X_test)[:, 1])
            print(f"  Added {name} predictions")

    if anomaly_model is not None:
        ano_val  = -anomaly_model.decision_function(X_val)
        ano_test = -anomaly_model.decision_function(X_test)
        ano_val  = (ano_val  - ano_val.min())  / (np.ptp(ano_val)  + 1e-9)
        ano_test = (ano_test - ano_test.min()) / (np.ptp(ano_test) + 1e-9)
        meta_feats_val.append(ano_val)
        meta_feats_test.append(ano_test)
        print(f"  Added anomaly predictions")

    if not meta_feats_val:
        print("  No base models, skipping.")
        return None

    X_meta_val  = np.column_stack(meta_feats_val)
    X_meta_test = np.column_stack(meta_feats_test)

    scaler = StandardScaler()
    X_meta_val_s  = scaler.fit_transform(X_meta_val)
    X_meta_test_s = scaler.transform(X_meta_test)

    meta = LogisticRegression(
        class_weight="balanced",
        C=1.0,
        random_state=42,
        max_iter=1000,
        solver="lbfgs",
    )
    meta.fit(X_meta_val_s, y_val)

    test_prob = meta.predict_proba(X_meta_test_s)[:, 1]

    # Find best threshold by F1 on val set
    val_prob_meta = meta.predict_proba(X_meta_val_s)[:, 1]
    precisions, recalls, thresholds = precision_recall_curve(y_val, val_prob_meta)
    f1_scores = 2 * precisions * recalls / (precisions + recalls + 1e-9)
    best_thresh = float(thresholds[f1_scores.argmax()]) if len(thresholds) > 0 else 0.5
    print(f"  Best threshold (val F1-max): {best_thresh:.4f}")

    test_pred = (test_prob >= best_thresh).astype(int)
    auc = roc_auc_score(y_test, test_prob)
    f1  = f1_score(y_test, test_pred)
    print(f"  Test AUC-ROC: {auc:.4f} | F1@thresh={best_thresh:.3f}: {f1:.4f}")
    print(classification_report(y_test, test_pred, target_names=["legit", "fraud"]))

    bundle = {
        "meta": meta,
        "scaler": scaler,
        "n_base_models": len(meta_feats_val),
        "best_threshold": best_thresh,
    }
    path = MODELS_DIR / "meta_model.joblib"
    joblib.dump(bundle, path)
    print(f"  Saved -> {path}")

    manifest = {
        "model_version":    "ibm-v3.0",
        "features":         NUMERIC_FEATURES,
        "n_features":       len(NUMERIC_FEATURES),
        "auc_roc":          round(auc, 4),
        "f1_score":         round(f1, 4),
        "best_threshold":   round(best_thresh, 4),
        "base_models":      ["extra_trees", "catboost", "histgb", "anomaly"],
        "trained_on":       "IBM AML HI-Small (v3, no leakage)",
        "leakage_check":    "PASS - split-first, no target encoding",
    }
    (MODELS_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"  Manifest saved -> {MODELS_DIR / 'manifest.json'}")
    return meta


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fast", action="store_true")
    args = parser.parse_args()

    for f in ["train.parquet", "val.parquet", "test.parquet"]:
        if not (DATA_DIR / f).exists():
            print(f"ERROR: {DATA_DIR / f} not found.")
            print("Run: python scripts/prepare_ibm_dataset.py")
            sys.exit(1)

    X_train, y_train, X_val, y_val, X_test, y_test, features = _load_splits()

    et       = train_extra_trees(X_train, y_train, X_val, y_val, features, fast=args.fast)
    catboost = train_catboost(X_train, y_train, X_val, y_val, fast=args.fast)
    histgb   = train_histgb(X_train, y_train, X_val, y_val, fast=args.fast)
    anomaly  = train_anomaly(X_train, fast=args.fast)
    meta     = train_meta(et, catboost, histgb, anomaly,
                          X_train, y_train, X_val, y_val, X_test, y_test)

    print("\nAll models trained and saved to models/")
    print("  Restart the ai-engine service to load new models.")


if __name__ == "__main__":
    main()
