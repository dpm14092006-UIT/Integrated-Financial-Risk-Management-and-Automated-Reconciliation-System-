import logging
import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from src.feature_engineering import build_transaction_features
from src.v4_runtime import V4Runtime

_AI_ENGINE_ROOT = Path(__file__).resolve().parents[1]
_REPORTS_DIR = _AI_ENGINE_ROOT / "reports" / "20m"

_REPORT_FILES: dict[str, str] = {
    "validation": "validation_report.json",
    "robustness": "robustness_report.json",
    "explainability": "explainability_report.json",
    "monitoring": "monitoring_report.json",
    "regulator": "regulator_package.json",
}

_REPORT_LISTS: dict[str, str] = {
    "audit-trail": "audit_trail_sample.json",
}

_REGULATOR_DOCS: dict[str, str] = {
    "methodology": "reg_methodology.json",
    "bias-fairness": "reg_bias_fairness.json",
    "limitations": "reg_limitations.json",
    "change-management": "reg_change_management.json",
    "independent-validation": "reg_independent_validation.json",
    "pipeline-documentation": "reg_pipeline_documentation.json",
}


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
    if score >= 0.99:
        return "CRITICAL"
    if score >= 0.95:
        return "HIGH"
    if score >= 0.85:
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
async def health() -> dict[str, Any]:
    payload: dict[str, Any] = {
        "status": "ok",
        "model_loaded": runtime is not None,
        "model_version": runtime.manifest.get("model_version", "heuristic-v0") if runtime is not None else "heuristic-v0",
    }
    if runtime is not None:
        payload["manifest"] = runtime.manifest
        payload["threshold_config"] = _read_runtime_json("threshold_config.json")
        payload["monitoring_config"] = _read_runtime_json("monitoring_config.json")
    return payload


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
        from fastapi.concurrency import run_in_threadpool
        # predict_transaction is CPU-bound — offload to threadpool so async event
        # loop is not blocked when many concurrent requests arrive.
        result = await run_in_threadpool(runtime.predict_transaction, payload)
        return result.model_dump()
    return _heuristic_score(payload)


@app.post("/predict")
async def predict(requests: list[RiskRequest | dict[str, Any]]) -> list[dict[str, Any]]:
    payloads = [item if isinstance(item, dict) else item.model_dump() for item in requests]
    if runtime is not None:
        from fastapi.concurrency import run_in_threadpool
        predictions = await run_in_threadpool(runtime.predict_transactions, payloads)
        return [prediction.model_dump() for prediction in predictions]
    return [_heuristic_score(payload) for payload in payloads]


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
                "direction": "increase_risk" if risk_score >= 0.85 else "neutral",
            }
        ],
        "latency_ms": 0.0,
        "explanation_text": "Rule-based heuristic fallback",
    }


def _read_report_json(filename: str) -> dict[str, Any]:
    path = _REPORTS_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Report not found: {filename}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid JSON in report: {filename}") from exc


@app.get("/reports")
async def list_reports() -> dict[str, Any]:
    available = {}
    for name, filename in {**_REPORT_FILES, **_REPORT_LISTS}.items():
        path = _REPORTS_DIR / filename
        available[name] = {"filename": filename, "exists": path.exists(), "size_bytes": path.stat().st_size if path.exists() else 0}
    regulator_docs = {}
    for name, filename in _REGULATOR_DOCS.items():
        path = _REPORTS_DIR / filename
        regulator_docs[name] = {"filename": filename, "exists": path.exists(), "size_bytes": path.stat().st_size if path.exists() else 0}
    model_card_path = (runtime.models_dir / "model_card.json") if runtime else None
    return {
        "reports": available,
        "regulator_docs": regulator_docs,
        "model_card": {"exists": model_card_path.exists() if model_card_path else False},
    }


@app.get("/model-card")
async def get_model_card() -> dict[str, Any]:
    if runtime is None:
        raise HTTPException(status_code=503, detail="Model not loaded")
    path = runtime.models_dir / "model_card.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="model_card.json not found")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Failed to read model card") from exc


@app.get("/reports/regulator/{doc_name}")
async def get_regulator_doc(doc_name: str) -> dict[str, Any]:
    if doc_name not in _REGULATOR_DOCS:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown regulator doc '{doc_name}'. Available: {list(_REGULATOR_DOCS)}",
        )
    return _read_report_json(_REGULATOR_DOCS[doc_name])


@app.get("/reports/{report_name}")
async def get_report(report_name: str) -> Any:
    if report_name in _REPORT_FILES:
        return _read_report_json(_REPORT_FILES[report_name])
    if report_name in _REPORT_LISTS:
        path = _REPORTS_DIR / _REPORT_LISTS[report_name]
        if not path.exists():
            raise HTTPException(status_code=404, detail=f"Report not found: {report_name}")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=422, detail=f"Invalid JSON: {report_name}") from exc
        return {"entries": data, "count": len(data)} if isinstance(data, list) else data
    raise HTTPException(
        status_code=404,
        detail=f"Unknown report '{report_name}'. Available: {list(_REPORT_FILES) + list(_REPORT_LISTS)}",
    )


def _read_runtime_json(filename: str) -> dict[str, Any] | None:
    if runtime is None:
        return None
    path = runtime.models_dir / filename
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        logger.exception("Failed to read runtime metadata file %s", path)
        return None
