from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import polars as pl
from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score

sys.path.append(str(Path(__file__).resolve().parents[1]))

from src.feature_engineering import FeatureEngineer
from src.models.anomaly_detector import AnomalyDetector
from src.models.catboost_model import CatBoostRiskModel
from src.models.lgbm_model import LGBMClassifier
from src.models.meta_model import MetaModel


FEATURE_DIR = Path("../data/features")
ARTIFACT_DIR = Path("artifacts")
TARGET_COLUMN = "is_laundering"
META_FEATURES = [
    "anomaly_score",
    "lgbm_score",
    "catboost_score",
    "amount_log",
    "txn_count_1h",
    "txn_count_24h",
    "fan_out_ratio",
    "circular_flag",
    "currency_mismatch",
]


def main() -> None:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    raw = _load_feature_source()
    train_df, val_df, test_df = _time_split(raw)

    feature_engineer = FeatureEngineer().fit(train_df)
    X_train_frame = feature_engineer.transform(train_df)
    X_val_frame = feature_engineer.transform(val_df)
    X_test_frame = feature_engineer.transform(test_df)

    y_train = _target(train_df)
    y_val = _target(val_df)
    y_test = _target(test_df)

    feature_names = _numeric_feature_names(X_train_frame)
    X_train = _matrix(X_train_frame, feature_names)
    X_val = _matrix(X_val_frame, feature_names)
    X_test = _matrix(X_test_frame, feature_names)

    anomaly = AnomalyDetector().fit(X_train)
    train_anomaly = anomaly.predict(X_train)["anomaly_score"].reshape(-1, 1)
    val_anomaly = anomaly.predict(X_val)["anomaly_score"].reshape(-1, 1)
    test_anomaly = anomaly.predict(X_test)["anomaly_score"].reshape(-1, 1)

    X_train_lgbm = np.hstack([X_train, train_anomaly])
    X_val_lgbm = np.hstack([X_val, val_anomaly])
    X_test_lgbm = np.hstack([X_test, test_anomaly])
    lgbm_features = feature_names + ["anomaly_score"]

    lgbm = LGBMClassifier(feature_names=lgbm_features).fit(X_train_lgbm, y_train, X_val_lgbm, y_val)
    train_lgbm = lgbm.predict_proba(X_train_lgbm).reshape(-1, 1)
    val_lgbm = lgbm.predict_proba(X_val_lgbm).reshape(-1, 1)
    test_lgbm = lgbm.predict_proba(X_test_lgbm).reshape(-1, 1)

    catboost = CatBoostRiskModel(feature_names=lgbm_features).fit(X_train_lgbm, y_train, X_val_lgbm, y_val)
    train_catboost = catboost.predict_proba(X_train_lgbm).reshape(-1, 1)
    val_catboost = catboost.predict_proba(X_val_lgbm).reshape(-1, 1)
    test_catboost = catboost.predict_proba(X_test_lgbm).reshape(-1, 1)

    meta_train = _build_meta_matrix(X_train_frame, train_anomaly, train_lgbm, train_catboost)
    meta_val = _build_meta_matrix(X_val_frame, val_anomaly, val_lgbm, val_catboost)
    meta_test = _build_meta_matrix(X_test_frame, test_anomaly, test_lgbm, test_catboost)

    meta_model = MetaModel(feature_names=META_FEATURES).fit(meta_train, y_train)

    anomaly.save(str(ARTIFACT_DIR / "anomaly.pkl"))
    lgbm.save(str(ARTIFACT_DIR / "lgbm.pkl"))
    catboost.save(str(ARTIFACT_DIR / "catboost.pkl"))
    meta_model.save(str(ARTIFACT_DIR / "meta.pkl"))
    feature_engineer.save_config(str(ARTIFACT_DIR / "feature_config.json"))
    _append_feature_names(ARTIFACT_DIR / "feature_config.json", lgbm_features)

    _print_metrics("Anomaly", test_anomaly.ravel(), y_test)
    _print_metrics("LightGBM", test_lgbm.ravel(), y_test)
    _print_metrics("CatBoost", test_catboost.ravel(), y_test)
    _print_metrics("Meta", meta_model.predict_proba(meta_test), y_test)


def _load_feature_source() -> pl.DataFrame:
    candidates = sorted(FEATURE_DIR.glob("*.parquet"))
    if not candidates:
        raise FileNotFoundError(f"No Parquet feature files found in {FEATURE_DIR}")
    frames = [pl.read_parquet(path) for path in candidates]
    return pl.concat(frames, how="diagonal_relaxed")


def _time_split(df: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    sort_col = "timestamp" if "timestamp" in df.columns else df.columns[0]
    df_sorted = df.sort(sort_col)
    n = len(df_sorted)
    if n < 10:
        raise ValueError("Need at least 10 rows for train/validation/test split")
    return df_sorted[: int(n * 0.70)], df_sorted[int(n * 0.70) : int(n * 0.85)], df_sorted[int(n * 0.85) :]


def _target(df: pl.DataFrame) -> np.ndarray:
    if TARGET_COLUMN not in df.columns:
        raise ValueError(f"Training data must include target column: {TARGET_COLUMN}")
    return df.get_column(TARGET_COLUMN).cast(pl.Int8).to_numpy().astype(np.int64)


def _numeric_feature_names(frame: pl.DataFrame) -> list[str]:
    return [name for name, dtype in zip(frame.columns, frame.dtypes, strict=False) if dtype.is_numeric() and name != TARGET_COLUMN]


def _matrix(frame: pl.DataFrame, feature_names: list[str]) -> np.ndarray:
    return frame.select(feature_names).fill_null(0).to_numpy().astype(np.float32)


def _append_feature_names(path: Path, feature_names: list[str]) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["feature_names"] = feature_names
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def _build_meta_matrix(
    frame: pl.DataFrame,
    anomaly_score: np.ndarray,
    lgbm_score: np.ndarray,
    catboost_score: np.ndarray,
) -> np.ndarray:
    meta_frame = frame.with_columns(
        pl.Series("anomaly_score", anomaly_score.ravel().tolist()),
        pl.Series("lgbm_score", lgbm_score.ravel().tolist()),
        pl.Series("catboost_score", catboost_score.ravel().tolist()),
    )
    available = [name for name in META_FEATURES if name in meta_frame.columns]
    return meta_frame.select(available).fill_null(0).to_numpy().astype(np.float32)


def _print_metrics(name: str, scores: np.ndarray, y_true: np.ndarray) -> None:
    predictions = (scores >= 0.5).astype(int)
    print(
        f"{name}: "
        f"AUC-ROC={roc_auc_score(y_true, scores):.4f} "
        f"Precision={precision_score(y_true, predictions, zero_division=0):.4f} "
        f"Recall={recall_score(y_true, predictions, zero_division=0):.4f} "
        f"F1={f1_score(y_true, predictions, zero_division=0):.4f}"
    )


if __name__ == "__main__":
    main()
