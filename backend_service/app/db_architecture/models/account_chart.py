from dataclasses import dataclass
from typing import Optional

from .base_model import BaseModel


@dataclass
class ChartOfAccount(BaseModel):
    account_code: str
    account_name: str
    parent_code: Optional[str] = None
    is_active: bool = True
