from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import polars as pl
import shap
import yaml
from pydantic import BaseModel

from src.feature_engineering import FeatureEngineer
from src.models.anomaly_detector import AnomalyDetector
from src.models.catboost_model import CatBoostRiskModel
from src.models.lgbm_model import LGBMClassifier
from src.models.meta_model import MetaModel


ARTIFACT_DIR = Path("artifacts")
CONFIG_PATH = Path("config.yaml")


class FeatureWeight(BaseModel):
    feature: str
    weight: float
    value: float
    direction: str


class RiskPrediction(BaseModel):
    transaction_id: str
    score: float
    risk_level: str
    anomaly_score: float
    lgbm_score: float
    catboost_score: float = 0.0
    feature_weights: list[FeatureWeight]
    model_version: str
    latency_ms: float


def load_feature_names(path: str | Path = ARTIFACT_DIR / "feature_config.json") -> list[str]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return list(payload.get("feature_names", []))


FEATURE_NAMES: list[str] = []
if (ARTIFACT_DIR / "feature_config.json").exists():
    FEATURE_NAMES = load_feature_names()


class StackingEnsemble:
    def __init__(
        self,
        artifact_dir: str | Path = ARTIFACT_DIR,
        config_path: str | Path = CONFIG_PATH,
    ) -> None:
        self.artifact_dir = Path(artifact_dir)
        self.config = _load_yaml(config_path)
        self.anomaly = AnomalyDetector.load(str(self.artifact_dir / "anomaly.pkl"))
        self.lgbm = LGBMClassifier.load(str(self.artifact_dir / "lgbm.pkl"))
        self.catboost = CatBoostRiskModel.load(str(self.artifact_dir / "catboost.pkl"))
        self.meta = MetaModel.load(str(self.artifact_dir / "meta.pkl"))
        self.feature_engineer = FeatureEngineer.load_config(str(self.artifact_dir / "feature_config.json"))
        self.feature_names = load_feature_names(self.artifact_dir / "feature_config.json")
        self.meta_features = list(
            self.config.get(
                "meta_features",
                [
                    "anomaly_score",
                    "lgbm_score",
                    "catboost_score",
                    "amount_log",
                    "txn_count_1h",
                    "txn_count_24h",
                    "fan_out_ratio",
                    "circular_flag",
                    "currency_mismatch",
                ],
            )
        )
        self.shap_top_n = int(self.config.get("shap_top_n", 6))

    def predict_single(self, raw_transaction: dict) -> RiskPrediction:
        t0 = time.perf_counter()
        transaction_id = str(raw_transaction.get("transaction_id") or raw_transaction.get("txn_ref") or "")

        df = pl.DataFrame([raw_transaction])
        features = self.feature_engineer.transform(df)
        numeric_frame = features.select(pl.col(pl.NUMERIC_DTYPES)).fill_null(0)
        base_feature_names = list(numeric_frame.columns)
        X = numeric_frame.to_numpy().astype(np.float32)

        anomaly_result = self.anomaly.predict(X)
        X_lgbm = np.hstack([X, anomaly_result["anomaly_score"].reshape(-1, 1)])
        lgbm_scores = self.lgbm.predict_proba(X_lgbm).reshape(-1, 1)
        catboost_scores = self.catboost.predict_proba(X_lgbm).reshape(-1, 1)

        meta_frame = _build_meta_frame(
            numeric_frame=numeric_frame,
            meta_features=self.meta_features,
            anomaly_score=float(anomaly_result["anomaly_score"][0]),
            lgbm_score=float(lgbm_scores[0][0]),
            catboost_score=float(catboost_scores[0][0]),
        )
        X_meta = meta_frame.to_numpy().astype(np.float32)
        final_score = self.meta.predict_proba(X_meta)[0]

        feature_weights = extract_top_features(
            lgbm_model=self.lgbm.model,
            catboost_model=self.catboost.model,
            model_input=X_lgbm,
            feature_names=base_feature_names + ["anomaly_score"],
            feature_values=X_lgbm[0],
            n=self.shap_top_n,
        )
        latency_ms = (time.perf_counter() - t0) * 1000

        return RiskPrediction(
            transaction_id=transaction_id,
            score=float(final_score),
            risk_level=classify_risk(float(final_score), self.config["risk_thresholds"]),
            anomaly_score=float(anomaly_result["anomaly_score"][0]),
            lgbm_score=float(lgbm_scores[0][0]),
            catboost_score=float(catboost_scores[0][0]),
            feature_weights=feature_weights,
            model_version=str(self.config["model_version"]),
            latency_ms=latency_ms,
        )


def extract_top_features(
    lgbm_model,
    catboost_model,
    model_input: np.ndarray,
    feature_names: list[str],
    feature_values: np.ndarray,
    n: int = 6,
) -> list[FeatureWeight]:
    lgbm_shap = _flatten_shap_values(shap.TreeExplainer(lgbm_model).shap_values(model_input))
    catboost_shap = _flatten_shap_values(shap.TreeExplainer(catboost_model).shap_values(model_input))

    combined_signed = (lgbm_shap + catboost_shap) / 2.0
    combined_abs = np.abs(combined_signed)
    total = float(combined_abs.sum())
    if total <= 0:
        weights = np.full_like(combined_abs, 1.0 / len(combined_abs), dtype=float)
    else:
        weights = combined_abs / total
    names = feature_names or [f"feature_{idx}" for idx in range(len(weights))]
    top_idx = np.argsort(weights)[::-1][:n]
    top_weights = weights[top_idx]
    top_weights = top_weights / top_weights.sum()
    assert np.isclose(top_weights.sum(), 1.0), "normalized feature weights must sum to 1.0"

    return [
        FeatureWeight(
            feature=names[i] if i < len(names) else f"feature_{i}",
            weight=round(float(top_weights[position]), 4),
            value=round(float(feature_values[i]), 4),
            direction="increase_risk" if combined_signed[i] > 1e-6 else "neutral",
        )
        for position, i in enumerate(top_idx)
    ]


def classify_risk(score: float, thresholds: dict[str, float]) -> str:
    if score < float(thresholds["LOW"]):
        return "LOW"
    if score < float(thresholds["MEDIUM"]):
        return "MEDIUM"
    if score < float(thresholds["HIGH"]):
        return "HIGH"
    return "CRITICAL"


def _numeric_matrix(frame: pl.DataFrame) -> np.ndarray:
    numeric = frame.select(pl.col(pl.NUMERIC_DTYPES)).fill_null(0)
    return numeric.to_numpy().astype(np.float32)


def _load_yaml(path: str | Path) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _build_meta_frame(
    numeric_frame: pl.DataFrame,
    meta_features: list[str],
    anomaly_score: float,
    lgbm_score: float,
    catboost_score: float,
) -> pl.DataFrame:
    frame = numeric_frame.with_columns(
        pl.lit(anomaly_score).alias("anomaly_score"),
        pl.lit(lgbm_score).alias("lgbm_score"),
        pl.lit(catboost_score).alias("catboost_score"),
    )
    available = [name for name in meta_features if name in frame.columns]
    if not available:
        raise ValueError("No configured meta features are available in transformed feature frame")
    return frame.select(available)


def _flatten_shap_values(values) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    if array.ndim == 3:
        return array[0, :, 0] if array.shape[-1] == 1 else array[0, :, -1]
    if array.ndim == 2:
        return array[0]
    return array.astype(float)
