from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from .base_model import BaseModel


@dataclass
class TransactionLog(BaseModel):
    tx_id: str
    event_ts: datetime
    sender_account: Optional[str] = None
    receiver_account: Optional[str] = None
    sender_bank: Optional[str] = None
    receiver_bank: Optional[str] = None
    amount: Optional[float] = None
    currency: Optional[str] = None
    reference: Optional[str] = None
    hash: Optional[str] = None
