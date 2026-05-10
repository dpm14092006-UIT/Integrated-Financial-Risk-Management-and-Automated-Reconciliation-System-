from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from .base_model import BaseModel


@dataclass
class GeneralLedger(BaseModel):
    entry_id: str
    account_code: str
    amount: float
    currency: str
    entry_ts: datetime
    reference: Optional[str] = None
