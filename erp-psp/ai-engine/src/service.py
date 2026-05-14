"""
service.py  ─  AI Engine FastAPI Service (V4-20M)
=================================================
Loads V4-20M stacking ensemble, serves:
  POST /score          — single transaction scoring
  POST /score/batch    — batch scoring
  GET  /health         — health + model version
  GET  /tiers          — multi-tier threshold config
  GET  /audit/{txn_id} — retrieve audit trail entry (in-memory stub)

Multi-tier threshold (không dùng single threshold):
  CRITICAL ≥ 0.99 → auto-block
  HIGH     0.95–0.99 → manual review 4h
  MEDIUM   0.85–0.95 → queue 24h
  LOW      < 0.85 → pass
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# ── Paths ──────────────────────────────────────────────────────────────────────
_HERE        = Path(__file__).resolve().parent
_ENGINE_ROOT = _HERE.parent
_MODELS_DIR  = _ENGINE_ROOT / "models" / "20m"
_THRESHOLD_CFG = _MODELS_DIR / "threshold_config.json"
_MANIFEST      = _MODELS_DIR / "manifest.json"

# ── Multi-tier thresholds (can be overridden by threshold_config.json) ─────────
_DEFAULT_TIERS = {
    "CRITICAL": 0.99,
    "HIGH":     0.95,
    "MEDIUM":   0.85,
    "LOW":      0.00,
}

NUMERIC_FEATURES = [
    "amount_log_norm", "is_round_number", "high_risk_channel", "currency_risk",
    "is_cross_border", "has_fx_conversion", "fx_diff_ratio", "is_high_value",
    "sender_activity", "sender_avg_log", "sender_zscore", "receiver_activity",
    "bank_pair_freq", "txn_count_1h", "txn_count_24h", "fan_out_ratio",
    "circular_flag", "amount_percentile_bank",
]

# In-memory audit trail (production: replace with DB/Kafka)
_audit_log: dict[str, dict] = {}


# ══════════════════════════════════════════════════════════════════════════════
# MODELS  (loaded at startup)
# ══════════════════════════════════════════════════════════════════════════════

class V4Ensemble:
    """Wraps the V4-20M stacking ensemble for inference."""

    def __init__(self):
        import joblib
        from catboost import CatBoostClassifier

        logger.info(f"Loading V4-20M models from {_MODELS_DIR}")
        self.et   = joblib.load(_MODELS_DIR / "extra_trees_model.joblib")
        self.cb   = CatBoostClassifier()
        self.cb.load_model(str(_MODELS_DIR / "catboost_model.cbm"))
        self.hg   = joblib.load(_MODELS_DIR / "histgb_model.joblib")
        self.ano  = joblib.load(_MODELS_DIR / "anomaly_detector.joblib")
        bundle    = joblib.load(_MODELS_DIR / "meta_model.joblib")
        self.meta    = bundle["meta"]
        self.scaler  = bundle["scaler"]
        self.manifest = json.loads(_MANIFEST.read_text()) if _MANIFEST.exists() else {}

        # Load tier config
        if _THRESHOLD_CFG.exists():
            cfg = json.loads(_THRESHOLD_CFG.read_text())
            self.tiers = {k: v["score_min"] for k, v in cfg.get("multi_tier", {}).items()}
        else:
            self.tiers = _DEFAULT_TIERS

        self.single_threshold = self.manifest.get("best_threshold", 0.9537)
        self.model_version    = self.manifest.get("model_version", "ibm-v4.0")
        logger.info(f"V4 ensemble loaded. Version={self.model_version}  threshold={self.single_threshold}")

    def score(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Returns (final_scores, base_scores_matrix [N, 4])"""
        s_et  = self.et.predict_proba(X)[:, 1]
        s_cb  = self.cb.predict_proba(X)[:, 1]
        s_hg  = self.hg.predict_proba(X)[:, 1]
        ano_r = -self.ano.decision_function(X)
        s_ano = (ano_r - ano_r.min()) / (np.ptp(ano_r) + 1e-9)

        X_meta  = np.column_stack([s_et, s_cb, s_hg, s_ano])
        X_meta_s = self.scaler.transform(X_meta)
        scores  = self.meta.predict_proba(X_meta_s)[:, 1]
        return scores, X_meta

    def get_tier(self, score: float) -> str:
        if score >= self.tiers.get("CRITICAL", 0.99):
            return "CRITICAL"
        if score >= self.tiers.get("HIGH", 0.95):
            return "HIGH"
        if score >= self.tiers.get("MEDIUM", 0.85):
            return "MEDIUM"
        return "LOW"

    def top_features(self, row: np.ndarray, n: int = 5) -> list[dict]:
        """Simple feature importance proxy using ExtraTrees built-in + raw feature values."""
        imp = self.et.feature_importances_
        weighted = [(NUMERIC_FEATURES[i], float(abs(row[i]) * imp[i]), float(row[i]))
                    for i in range(len(NUMERIC_FEATURES))]
        weighted.sort(key=lambda x: x[1], reverse=True)
        return [
            {"feature": f, "contribution": round(w, 5), "value": round(v, 4)}
            for f, w, v in weighted[:n]
        ]


# ══════════════════════════════════════════════════════════════════════════════
# SCHEMAS
# ══════════════════════════════════════════════════════════════════════════════

class TransactionFeatures(BaseModel):
    """18 pre-computed features for V4-20M inference.
    In production these are computed by the DuckDB feature pipeline."""
    transaction_id: str = Field(..., description="Unique transaction identifier")
    amount_log_norm:        float = Field(0.0, ge=0.0, le=1.0)
    is_round_number:        float = Field(0.0, ge=0.0, le=1.0)
    high_risk_channel:      float = Field(0.0, ge=0.0, le=1.0)
    currency_risk:          float = Field(0.0, ge=0.0, le=1.0)
    is_cross_border:        float = Field(0.0, ge=0.0, le=1.0)
    has_fx_conversion:      float = Field(0.0, ge=0.0, le=1.0)
    fx_diff_ratio:          float = Field(0.0)
    is_high_value:          float = Field(0.0, ge=0.0, le=1.0)
    sender_activity:        float = Field(0.0)
    sender_avg_log:         float = Field(0.0)
    sender_zscore:          float = Field(0.0)
    receiver_activity:      float = Field(0.0)
    bank_pair_freq:         float = Field(0.0)
    txn_count_1h:           float = Field(0.0)
    txn_count_24h:          float = Field(0.0)
    fan_out_ratio:          float = Field(0.0)
    circular_flag:          float = Field(0.0, ge=0.0, le=1.0)
    amount_percentile_bank: float = Field(0.0, ge=0.0, le=1.0)


class RiskResponse(BaseModel):
    transaction_id: str
    score: float
    risk_tier: str
    prediction: str
    recommended_action: str
    top_features: list[dict]
    base_scores: dict
    model_version: str
    feature_version: str
    threshold_used: float
    latency_ms: float
    timestamp: str


# ── Legacy request format (backward compat) ────────────────────────────────────
class RiskRequest(BaseModel):
    transaction_id: str
    channel: str
    amount: float
    currency: str


# ══════════════════════════════════════════════════════════════════════════════
# APP
# ══════════════════════════════════════════════════════════════════════════════

app = FastAPI(
    title="ERP PSP AI Engine — V4-20M",
    version="4.0.0",
    description="AML/Fraud detection ensemble. Multi-tier threshold, SHAP audit trail.",
)

ensemble: V4Ensemble | None = None

_ACTION_MAP = {
    "CRITICAL": "auto_block — hold + review ngay lập tức",
    "HIGH":     "manual_review — trong 4 giờ",
    "MEDIUM":   "secondary_queue — trong 24 giờ",
    "LOW":      "pass — spot-check tùy chính sách",
}

# High-risk currencies (fallback)
_HIGH_RISK_CURRENCIES = {"usdt", "btc", "eth", "xmr", "bitcoin", "ethereum"}


@app.on_event("startup")
async def load_models() -> None:
    global ensemble
    try:
        ensemble = V4Ensemble()
        logger.info("V4-20M ensemble loaded successfully")
    except Exception as e:
        ensemble = None
        logger.exception(f"V4 ensemble failed to load: {e} — falling back to heuristic scorer")


# ══════════════════════════════════════════════════════════════════════════════
# ENDPOINTS
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "model_version":  ensemble.model_version if ensemble else "heuristic-fallback",
        "model_loaded":   ensemble is not None,
        "feature_count":  len(NUMERIC_FEATURES),
        "timestamp":      datetime.now().isoformat(),
    }


@app.get("/tiers")
async def tiers() -> dict:
    if ensemble:
        return {
            "tiers": ensemble.tiers,
            "model_version": ensemble.model_version,
            "single_threshold": ensemble.single_threshold,
            "actions": _ACTION_MAP,
        }
    return {"tiers": _DEFAULT_TIERS, "model_version": "not_loaded", "actions": _ACTION_MAP}


@app.post("/score/v4", response_model=RiskResponse)
async def score_v4(req: TransactionFeatures) -> RiskResponse:
    """
    Score a single transaction using V4-20M ensemble.
    Accepts pre-computed 18 features (from DuckDB feature pipeline).
    """
    t0 = time.perf_counter()

    if ensemble is None:
        raise HTTPException(status_code=503, detail="V4 ensemble not loaded. Check logs.")

    # Build feature vector
    row = np.array([getattr(req, f) for f in NUMERIC_FEATURES], dtype=np.float32).reshape(1, -1)
    row = np.nan_to_num(row, nan=0.0, posinf=0.0, neginf=0.0)

    # Score
    scores, base_matrix = ensemble.score(row)
    score      = float(scores[0])
    tier       = ensemble.get_tier(score)
    y_pred     = int(score >= ensemble.single_threshold)
    top_feats  = ensemble.top_features(row[0])
    latency_ms = (time.perf_counter() - t0) * 1000

    base_scores = {
        "extra_trees": round(float(base_matrix[0, 0]), 4),
        "catboost":    round(float(base_matrix[0, 1]), 4),
        "histgbm":     round(float(base_matrix[0, 2]), 4),
        "anomaly":     round(float(base_matrix[0, 3]), 4),
    }

    response = RiskResponse(
        transaction_id  = req.transaction_id,
        score           = round(score, 4),
        risk_tier       = tier,
        prediction      = "fraud" if y_pred else "legit",
        recommended_action = _ACTION_MAP[tier],
        top_features    = top_feats,
        base_scores     = base_scores,
        model_version   = ensemble.model_version,
        feature_version = "v4.0-18features",
        threshold_used  = ensemble.single_threshold,
        latency_ms      = round(latency_ms, 2),
        timestamp       = datetime.now().isoformat(),
    )

    # Audit trail
    _audit_log[req.transaction_id] = {
        **response.dict(),
        "decision_action":   _ACTION_MAP[tier],
        "reviewer_feedback": None,
    }

    return response


@app.post("/score/v4/batch")
async def score_v4_batch(requests: list[TransactionFeatures]) -> list[RiskResponse]:
    """Batch scoring — up to 1000 transactions."""
    if not requests:
        return []
    if len(requests) > 1000:
        raise HTTPException(status_code=400, detail="Max batch size is 1000")

    if ensemble is None:
        raise HTTPException(status_code=503, detail="V4 ensemble not loaded.")

    t0 = time.perf_counter()

    X = np.array(
        [[getattr(r, f) for f in NUMERIC_FEATURES] for r in requests],
        dtype=np.float32
    )
    X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)

    scores, base_matrix = ensemble.score(X)
    latency_ms = (time.perf_counter() - t0) * 1000 / len(requests)

    results = []
    for i, req in enumerate(requests):
        score  = float(scores[i])
        tier   = ensemble.get_tier(score)
        y_pred = int(score >= ensemble.single_threshold)
        top_feats = ensemble.top_features(X[i])
        base_scores = {
            "extra_trees": round(float(base_matrix[i, 0]), 4),
            "catboost":    round(float(base_matrix[i, 1]), 4),
            "histgbm":     round(float(base_matrix[i, 2]), 4),
            "anomaly":     round(float(base_matrix[i, 3]), 4),
        }
        r = RiskResponse(
            transaction_id  = req.transaction_id,
            score           = round(score, 4),
            risk_tier       = tier,
            prediction      = "fraud" if y_pred else "legit",
            recommended_action = _ACTION_MAP[tier],
            top_features    = top_feats,
            base_scores     = base_scores,
            model_version   = ensemble.model_version,
            feature_version = "v4.0-18features",
            threshold_used  = ensemble.single_threshold,
            latency_ms      = round(latency_ms, 2),
            timestamp       = datetime.now().isoformat(),
        )
        _audit_log[req.transaction_id] = {**r.dict(), "reviewer_feedback": None}
        results.append(r)

    return results


@app.get("/audit/{transaction_id}")
async def get_audit(transaction_id: str) -> dict:
    """Retrieve audit trail entry for a transaction."""
    if transaction_id not in _audit_log:
        raise HTTPException(status_code=404, detail=f"Audit entry not found: {transaction_id}")
    return _audit_log[transaction_id]


# ── Backward-compatible legacy endpoints ──────────────────────────────────────
@app.get("/health-legacy")
async def health_legacy() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/score")
async def score_legacy(request: RiskRequest) -> dict:
    """
    Legacy endpoint — accepts channel/amount/currency.
    Builds partial feature vector from raw fields (limited accuracy).
    Use /score/v4 with full 18 features for production.
    """
    currency_risk   = 1.0 if request.currency.lower() in _HIGH_RISK_CURRENCIES else 0.0
    channel_risk    = 1.0 if request.channel.lower() in {"bitcoin", "crypto", "wire_transfer"} else 0.0
    amount_log_norm = min(1.0, float(np.log1p(request.amount)) / 20.0)
    is_round        = 1.0 if (request.amount % 1000 == 0 or request.amount % 10000 == 0) else 0.0
    is_high_value   = 1.0 if request.amount > 50000 else 0.0

    # Fill remaining features with 0 (conservative — no false blocks from unknown features)
    row = np.zeros((1, len(NUMERIC_FEATURES)), dtype=np.float32)
    row[0, 0]  = amount_log_norm
    row[0, 1]  = is_round
    row[0, 2]  = channel_risk
    row[0, 3]  = currency_risk
    row[0, 7]  = is_high_value

    if ensemble:
        scores, _ = ensemble.score(row)
        score = float(scores[0])
        tier  = ensemble.get_tier(score)
    else:
        # Pure heuristic fallback
        score = min(1.0, 0.4 * amount_log_norm + 0.35 * channel_risk + 0.15 * currency_risk + 0.10 * is_round)
        tier  = "CRITICAL" if score >= 0.99 else ("HIGH" if score >= 0.95 else ("MEDIUM" if score >= 0.85 else "LOW"))

    return {
        "transaction_id":     request.transaction_id,
        "risk_score":         round(score, 4),
        "risk_level":         tier,
        "recommended_action": _ACTION_MAP[tier],
        "model_version":      ensemble.model_version if ensemble else "heuristic-fallback",
        "note":               "Use POST /score/v4 with full 18 features for production accuracy",
    }


@app.post("/predict")
async def predict_legacy(requests: list[RiskRequest]) -> list[dict]:
    results = []
    for r in requests:
        result = await score_legacy(r)
        results.append(result)
    return results
