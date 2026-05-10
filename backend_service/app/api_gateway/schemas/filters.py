from dataclasses import dataclass
from typing import Optional


@dataclass
class TransactionFilters:
    status: Optional[str] = None
    risk_level: Optional[str] = None
    include_deleted: bool = False
    limit: int = 50
    offset: int = 0
    query: Optional[str] = None
