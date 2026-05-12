import logging

from fastapi import FastAPI
from pydantic import BaseModel

from src.feature_engineering import build_transaction_features

try:
    from src.models.stacking_ensemble import StackingEnsemble
except Exception:
    StackingEnsemble = None


class RiskRequest(BaseModel):
    transaction_id: str
    channel: str
    amount: float
    currency: str


app = FastAPI(title="ERP PSP AI Engine", version="0.1.0")
ensemble = None
logger = logging.getLogger(__name__)

# Currencies that carry additional AML/regulatory risk
_HIGH_RISK_CURRENCIES = {"usdt", "btc", "eth", "xmr"}

# Weights for the rule-based fallback scorer (must sum to 1.0)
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
    global ensemble
    if StackingEnsemble is None:
        ensemble = None
        logger.warning("AI engine: StackingEnsemble unavailable (missing deps), using heuristic fallback")
        return
    try:
        ensemble = StackingEnsemble()
        logger.info("AI engine loaded hybrid ensemble artifacts")
    except Exception:
        ensemble = None
        logger.exception("AI engine falling back to heuristic scorer because ensemble failed to load")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/score")
async def score(request: RiskRequest) -> dict[str, float | str]:
    if ensemble is not None:
        return ensemble.predict_single(request.model_dump()).model_dump()

    # Fix: fallback scoring used only 2 of 30+ engineered features.  The updated
    # rule-based model incorporates amount magnitude, channel risk, currency risk,
    # and round-number structuring signals, weighted by domain importance.
    features = build_transaction_features(request.model_dump())

    amount_score = min(1.0, features.get("amount_log", 0.0) / 20.0)
    channel_score = float(features.get("high_risk_channel", 0.0))
    currency_score = 1.0 if request.currency.lower() in _HIGH_RISK_CURRENCIES else 0.0
    round_score = float(features.get("round_number", 0.0))

    risk_score = min(
        1.0,
        amount_score * _W_AMOUNT
        + channel_score * _W_CHANNEL
        + currency_score * _W_CURRENCY
        + round_score * _W_ROUND,
    )

    return {
        "transaction_id": request.transaction_id,
        "risk_score": round(risk_score, 4),
        "risk_level": _risk_level(risk_score),
    }


@app.post("/predict")
async def predict(requests: list[RiskRequest]) -> list[dict[str, float | str | list]]:
    results = []
    for request in requests:
        if ensemble is not None:
            results.append(ensemble.predict_single(request.model_dump()).model_dump())
            continue

        features = build_transaction_features(request.model_dump())
        amount_score = min(1.0, features.get("amount_log", 0.0) / 20.0)
        channel_score = float(features.get("high_risk_channel", 0.0))
        currency_score = 1.0 if request.currency.lower() in _HIGH_RISK_CURRENCIES else 0.0
        round_score = float(features.get("round_number", 0.0))
        risk_score = min(
            1.0,
            amount_score * _W_AMOUNT
            + channel_score * _W_CHANNEL
            + currency_score * _W_CURRENCY
            + round_score * _W_ROUND,
        )
        results.append(
            {
                "transaction_id": request.transaction_id,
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
            }
        )
    return results
