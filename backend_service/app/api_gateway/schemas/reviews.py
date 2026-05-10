from typing import Optional
from pydantic import BaseModel


class ReviewCreate(BaseModel):
    actor_role: str
    action: str
    note: Optional[str] = None


class ReviewRead(BaseModel):
    id: str
    tx_id: str
    actor_role: str
    action: str
    note: Optional[str] = None
    created_at: str
