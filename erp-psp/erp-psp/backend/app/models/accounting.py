from datetime import datetime
from decimal import Decimal

from sqlmodel import Field, SQLModel


class JournalEntry(SQLModel, table=False):
    id: str = Field(primary_key=True)
    transaction_id: str
    account_code: str
    debit: Decimal = Decimal("0.00")
    credit: Decimal = Decimal("0.00")
    created_at: datetime | None = None
