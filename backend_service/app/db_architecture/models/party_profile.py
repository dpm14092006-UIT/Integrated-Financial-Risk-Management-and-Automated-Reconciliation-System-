from dataclasses import dataclass
from typing import Optional

from .base_model import BaseModel


@dataclass
class CustomerVendorProfile(BaseModel):
    party_id: str
    name: str
    role: str
    risk_tier: Optional[str] = None
