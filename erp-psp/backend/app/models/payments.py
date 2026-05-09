from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Channel(str, Enum):
    FIAT = "FIAT"
    EWALLET = "EWALLET"
    CRYPTO = "CRYPTO"


class Direction(str, Enum):
    INBOUND = "INBOUND"
    OUTBOUND = "OUTBOUND"


class MatchStatus(str, Enum):
    MATCHED = "MATCHED"
    PARTIAL = "PARTIAL"
    UNMATCHED = "UNMATCHED"
    PENDING = "PENDING"


class Transaction(SQLModel, table=True):
    __tablename__ = "transactions"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    txn_ref: str = Field(unique=True)
    txn_date: datetime
    amount: Decimal
    currency: str
    channel: Channel
    direction: Direction
    counterparty_bank: str | None = None
    counterparty_account: str | None = None
    status: str = "PENDING"
    raw_payload: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class BankStatement(SQLModel, table=True):
    __tablename__ = "bank_statements"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    statement_ref: str
    bank_code: str
    txn_date: date
    amount: Decimal
    currency: str
    description: str
    matched_status: MatchStatus = MatchStatus.PENDING
    imported_at: datetime = Field(default_factory=utcnow)


class ReconciliationResult(SQLModel, table=True):
    __tablename__ = "reconciliation_results"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    transaction_id: UUID
    statement_id: UUID
    match_type: MatchStatus
    difference_amount: Decimal = Decimal("0")
    difference_reason: str | None = None
    resolved_by: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)
