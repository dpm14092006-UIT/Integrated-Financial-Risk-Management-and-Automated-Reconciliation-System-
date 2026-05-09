from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class FeatureWeight(BaseModel):
    feature: str
    weight: float
    value: float


class TransactionInput(BaseModel):
    tx_id: str
    sender_account: str | None = None
    receiver_account: str | None = None
    amount: float = 0.0
    currency: str | None = None
    reference: str | None = None
    is_laundering_oracle: bool | None = None
    raw_payload: dict[str, Any] | None = None


class RiskPrediction(BaseModel):
    tx_id: str
    score: float = Field(ge=0.0, le=1.0)
    risk_level: str
    model_version: str
    feature_weights: list[FeatureWeight]
    attention_masks: list[float] = []


class RiskScoreOut(BaseModel):
    id: str
    tx_id: str
    scored_at: datetime
    aml_score_0_100: int
    anomaly_score_0_100: int
    score: float | None = None
    risk_level: str
    model_version: str | None = None
    is_laundering_oracle: bool | None = None
    reasons: dict[str, Any] | None = None


class XAIExplanationOut(BaseModel):
    id: str
    risk_score_id: str
    feature_weights: list[FeatureWeight]
    attention_masks: list[float]
    explanation_text: str
    created_at: datetime


class STRReportOut(BaseModel):
    id: str
    transaction_id: str
    risk_score_id: str
    report_date: date
    submitted_by: str
    status: str
    payload: dict[str, Any]
    created_at: datetime


class RiskAlertEvent(BaseModel):
    transaction_id: str
    risk_score: float
    risk_level: str
    xai_summary: list[FeatureWeight]
