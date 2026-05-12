from __future__ import annotations

import sys
import pathlib

# Make backend modules importable when running inside the bento container.
_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "backend_service" / "app"))

import json
from typing import Any

import bentoml
from pydantic import BaseModel, Field

from ai_engine.ensemble_manager import StackingEnsembleCoordinator
from ai_engine.models.lightgbm_runner import LightGBMFastClassifier
from ai_engine.models.pyod_filter import SUODAnomalyDetector
from ai_engine.models.tabnet_runner import TabNetDeepClassifier


# ---------------------------------------------------------------------------
# I/O schemas
# ---------------------------------------------------------------------------

class TransactionInput(BaseModel):
    tx_id: str
    sender_account: str | None = None
    receiver_account: str | None = None
    amount: float = 0.0
    currency: str | None = None
    reference: str | None = None
    is_laundering_oracle: bool | None = None
    raw_payload: dict[str, Any] | None = None


class FeatureWeight(BaseModel):
    feature: str
    weight: float
    value: float


class RiskPrediction(BaseModel):
    tx_id: str
    score: float = Field(ge=0.0, le=1.0)
    risk_level: str
    model_version: str
    feature_weights: list[FeatureWeight]
    attention_masks: list[float] = []


# ---------------------------------------------------------------------------
# BentoML service
# ---------------------------------------------------------------------------

@bentoml.service(
    name="sentinel-risk-engine",
    traffic={"timeout": 10},
    resources={"cpu": "2", "memory": "4Gi"},
)
class SentinelRiskEngine:
    # BentoML model reference — populated after `bentoml models save`.
    # Falls back gracefully when not yet packaged (e.g., during local dev).
    try:
        ensemble_ref = bentoml.models.get("stacking_ensemble:latest")
    except bentoml.exceptions.NotFound:
        ensemble_ref = None

    _MODEL_VERSION = "1.0.0"

    def __init__(self) -> None:
        self._coordinator = StackingEnsembleCoordinator(
            anomaly_detector=SUODAnomalyDetector(),
            lightgbm_model=LightGBMFastClassifier(),
            tabnet_model=TabNetDeepClassifier(),
        )

    @bentoml.api(
        batchable=True,
        batch_dim=0,
        max_batch_size=32,
        max_latency_ms=100,
    )
    def predict(self, inputs: list[TransactionInput]) -> list[RiskPrediction]:
        return [self._score_single(txn) for txn in inputs]

    @bentoml.api
    def health(self) -> dict:
        return {"status": "ok", "model_version": self._MODEL_VERSION}

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _score_single(self, txn: TransactionInput) -> RiskPrediction:
        features: dict[str, Any] = txn.model_dump()
        raw = self._coordinator.predict(features)

        lgbm: float = float(raw.get("lightgbm_score", 0.5))
        tabnet: float = float(raw.get("tabnet_score", 0.5))
        anomaly: float = float(raw.get("anomaly_score", 0.5))

        # Weighted ensemble: LightGBM 40 % + TabNet 40 % + anomaly 20 %
        score = round(lgbm * 0.4 + tabnet * 0.4 + anomaly * 0.2, 6)
        score = max(0.0, min(1.0, score))

        if score >= 0.8:
            risk_level = "CRITICAL"
        elif score >= 0.6:
            risk_level = "HIGH"
        elif score >= 0.3:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"

        feature_weights = [
            FeatureWeight(feature="lightgbm_score", weight=0.4, value=lgbm),
            FeatureWeight(feature="tabnet_score",   weight=0.4, value=tabnet),
            FeatureWeight(feature="anomaly_score",  weight=0.2, value=anomaly),
        ]

        return RiskPrediction(
            tx_id=txn.tx_id,
            score=score,
            risk_level=risk_level,
            model_version=self._MODEL_VERSION,
            feature_weights=feature_weights,
        )
