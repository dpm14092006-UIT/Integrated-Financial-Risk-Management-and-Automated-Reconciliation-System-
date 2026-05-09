from typing import Dict
from pydantic import BaseModel


class DashboardSummary(BaseModel):
    status_counts: Dict[str, int]
    risk_counts: Dict[str, int]
