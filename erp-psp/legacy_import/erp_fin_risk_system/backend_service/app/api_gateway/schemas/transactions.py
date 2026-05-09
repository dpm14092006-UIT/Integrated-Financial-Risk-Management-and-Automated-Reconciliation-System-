from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class TransactionCreate(BaseModel):
    event_ts: Optional[str] = None
    sender_account: Optional[str] = None
    receiver_account: Optional[str] = None
    amount: Optional[float] = None
    currency: Optional[str] = None
    reference: Optional[str] = None
    raw_payload: Optional[Dict[str, Any]] = None
    is_laundering_oracle: Optional[bool] = None


class ScoreRequest(BaseModel):
    is_laundering_oracle: Optional[bool] = None


class RiskScoreRead(BaseModel):
    scored_at: str
    aml_score_0_100: int
    anomaly_score_0_100: int
    risk_level: str
    is_laundering_oracle: Optional[bool] = None
    reasons: Optional[Dict[str, Any]] = None


class TransactionRead(BaseModel):
    id: str
    created_at: str
    event_ts: Optional[str] = None
    sender_account: Optional[str] = None
    receiver_account: Optional[str] = None
    amount: Optional[float] = None
    currency: Optional[str] = None
    reference: Optional[str] = None
    raw_payload: Optional[Dict[str, Any]] = None
    status: str
    is_deleted: bool
    risk: Optional[RiskScoreRead] = None


class TransactionListResponse(BaseModel):
    total: int
    items: List[TransactionRead]
