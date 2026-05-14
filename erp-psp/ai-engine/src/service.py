import logging
import os
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel

from src.feature_engineering import build_transaction_features
from src.v4_runtime import V4Runtime


class RiskRequest(BaseModel):
    transaction_id: str
    channel: str
    amount: float
    currency: str
    txn_ref: str | None = None
    txn_date: str | None = None
    direction: str | None = None
    counterparty_bank: str | None = None
    counterparty_account: str | None = None
    merchant_code: str | None = None
    raw_payload: dict[str, Any] | str | None = None


app = FastAPI(title="ERP PSP AI Engine", version="0.2.0")
runtime: V4Runtime | None = None
logger = logging.getLogger(__name__)

_HIGH_RISK_CURRENCIES = {"usdt", "btc", "eth", "xmr"}
_W_AMOUNT = 0.40
_W_CHANNEL = 0.35
_W_CURRENCY = 0.15
_W_ROUND = 0.10


def _risk_level(score: float) -> str:
    if score >= 0.75:
        return "CRITICAL"
    if score >= 0.50:
        return "HIGH"
    if score >= 0.25:
        return "MEDIUM"
    return "LOW"


@app.on_event("startup")
async def load_ensemble() -> None:
    global runtime
    models_dir = os.environ.get("MODEL_DIR", "models/20m")
    database_path = os.environ.get("DATABASE_PATH")
    try:
        runtime = V4Runtime(models_dir=models_dir, database_path=database_path)
        logger.info("AI engine loaded V4 runtime from %s", models_dir)
    except Exception:
        runtime = None
        logger.exception("AI engine falling back to heuristic scorer because V4 runtime failed to load")


@app.get("/health")
async def health() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "model_loaded": runtime is not None,
        "model_version": runtime.manifest.get("model_version", "heuristic-v0") if runtime is not None else "heuristic-v0",
    }


@app.get("/")
async def root() -> dict[str, str]:
    return {
        "service": "ERP PSP AI Engine",
        "status": "ok",
        "health": "/health",
        "docs": "/docs",
        "score": "/score",
        "predict": "/predict",
    }


@app.post("/score")
async def score(request: RiskRequest) -> dict[str, Any]:
    payload = request.model_dump()
    if runtime is not None:
        return runtime.predict_transaction(payload).model_dump()
    return _heuristic_score(payload)


@app.post("/predict")
async def predict(requests: list[RiskRequest | dict[str, Any]]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for item in requests:
        payload = item if isinstance(item, dict) else item.model_dump()
        if runtime is not None:
            results.append(runtime.predict_transaction(payload).model_dump())
        else:
            results.append(_heuristic_score(payload))
    return results


def _heuristic_score(payload: dict[str, Any]) -> dict[str, Any]:
    features = build_transaction_features(payload)
    amount_score = min(1.0, features.get("amount_log", 0.0) / 20.0)
    channel_score = float(features.get("high_risk_channel", 0.0))
    currency_score = 1.0 if str(payload.get("currency", "")).lower() in _HIGH_RISK_CURRENCIES else 0.0
    round_score = float(features.get("round_number", 0.0))

    risk_score = min(
        1.0,
        amount_score * _W_AMOUNT
        + channel_score * _W_CHANNEL
        + currency_score * _W_CURRENCY
        + round_score * _W_ROUND,
    )

    return {
        "transaction_id": payload.get("transaction_id", ""),
        "score": round(risk_score, 4),
        "risk_level": _risk_level(risk_score),
        "model_version": "heuristic-v0",
        "anomaly_score": round(channel_score, 4),
        "lgbm_score": round(risk_score, 4),
        "catboost_score": round(risk_score, 4),
        "feature_weights": [
            {
                "feature": "amount_log",
                "weight": 0.6,
                "value": round(features.get("amount_log", 0.0), 4),
                "direction": "increase_risk" if risk_score >= 0.6 else "neutral",
            }
        ],
        "latency_ms": 0.0,
        "explanation_text": "Rule-based heuristic fallback",
    }
