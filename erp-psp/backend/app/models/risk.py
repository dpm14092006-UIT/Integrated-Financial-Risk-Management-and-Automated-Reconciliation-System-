from datetime import date, datetime, timezone
from enum import Enum
from typing import Literal
from uuid import UUID, uuid4

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class RiskScore(SQLModel, table=True):
    __tablename__ = "risk_scores"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    transaction_id: UUID
    score: float
    risk_level: RiskLevel
    model_version: str
    scored_at: datetime = Field(default_factory=utcnow)


class XAIExplanation(SQLModel, table=True):
    __tablename__ = "xai_explanations"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    risk_score_id: UUID
    feature_weights: str
    attention_masks: str
    explanation_text: str
    created_at: datetime = Field(default_factory=utcnow)


class STRReport(SQLModel, table=True):
    __tablename__ = "str_reports"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    transaction_id: UUID
    risk_score_id: UUID
    report_date: date
    submitted_by: str
    status: Literal["DRAFT", "SUBMITTED", "ACKNOWLEDGED"] = "DRAFT"
    payload: str
    created_at: datetime = Field(default_factory=utcnow)
