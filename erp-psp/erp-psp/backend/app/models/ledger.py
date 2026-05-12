from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import field_validator
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AccountType(str, Enum):
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"
    EQUITY = "EQUITY"
    REVENUE = "REVENUE"
    EXPENSE = "EXPENSE"


class Account(SQLModel, table=True):
    __tablename__ = "accounts"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    code: str = Field(unique=True, max_length=20)
    name: str
    account_type: AccountType
    currency: str = "VND"
    parent_id: UUID | None = None
    is_active: bool = True
    created_at: datetime = Field(default_factory=utcnow)


class JournalEntry(SQLModel, table=True):
    __tablename__ = "journal_entries"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    entry_date: date
    reference: str
    description: str
    created_by: str
    status: Literal["POSTED", "VOID"] = "POSTED"
    created_at: datetime = Field(default_factory=utcnow)


class JournalLine(SQLModel, table=True):
    __tablename__ = "journal_lines"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    entry_id: UUID
    account_id: UUID
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")
    currency: str = "VND"
    exchange_rate: Decimal = Decimal("1")
    memo: str | None = None

    @field_validator("credit")
    @classmethod
    def not_both_nonzero(cls, v: Decimal, info) -> Decimal:
        debit = info.data.get("debit", Decimal("0"))
        if debit > 0 and v > 0:
            raise ValueError("A line cannot have both debit and credit > 0")
        return v
