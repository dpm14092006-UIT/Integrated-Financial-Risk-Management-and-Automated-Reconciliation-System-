import logging
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, Field

from app.core.config import Settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class EventType(str, Enum):
    RISK_ALERT = "risk.alert"
    RECON_COMPLETED = "recon.completed"
    JOURNAL_POSTED = "ledger.posted"
    TRANSACTION_IMPORT = "transaction.import"
    PING = "ping"


class BaseEvent(BaseModel):
    event_type: EventType
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=utcnow)
    source_service: str


class RiskAlertEvent(BaseEvent):
    event_type: EventType = EventType.RISK_ALERT
    source_service: str = "risk_service"
    transaction_id: str
    risk_score: float
    risk_level: str
    amount: Decimal
    currency: str
    xai_summary: list[dict]


class ReconciliationEvent(BaseEvent):
    event_type: EventType = EventType.RECON_COMPLETED
    source_service: str = "reconciliation_service"
    bank_code: str
    matched: int
    partial: int
    unmatched: int
    run_duration_seconds: float


class JournalPostedEvent(BaseEvent):
    event_type: EventType = EventType.JOURNAL_POSTED
    source_service: str = "ledger_service"
    entry_id: str
    amount: Decimal
    currency: str
    entry_type: str


class TransactionImportEvent(BaseEvent):
    event_type: EventType = EventType.TRANSACTION_IMPORT
    source_service: str = "transaction_import_service"
    job_id: str
    import_batch_id: str
    file_name: str
    status: str
    phase: str
    parquet_rows: int
    imported: int
    skipped: int
    high_cfo_review: int = 0
    critical_compliance_review: int = 0


def configure_logging(settings: Settings) -> None:
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
