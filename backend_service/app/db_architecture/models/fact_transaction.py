from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from .base_model import BaseModel


@dataclass
class FactTransaction(BaseModel):
    sender_account: str
    receiver_account: str
    amount: float
    currency: str
    tx_id: Optional[str] = None
    event_ts: Optional[str] = None
    event_ts_parsed: Optional[datetime] = None
    sender_bank: Optional[str] = None
    receiver_bank: Optional[str] = None
    reference: Optional[str] = None
    is_laundering: Optional[bool] = None
    amount_log: Optional[float] = None
    amount_bucket: Optional[str] = None
    has_reference: Optional[bool] = None
    event_hour: Optional[int] = None
    sender_receiver_pair: Optional[str] = None
