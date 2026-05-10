from dataclasses import dataclass
from typing import Optional

from .base_model import BaseModel


@dataclass
class DimAccount(BaseModel):
    account_number: str
    bank_name: str
    bank_id: str
    entity_id: str
    entity_name: str
    bank_name_norm: Optional[str] = None
    bank_group: Optional[str] = None
    entity_name_norm: Optional[str] = None
    account_number_len: Optional[int] = None
    account_hash: Optional[int] = None
    entity_id_len: Optional[int] = None
