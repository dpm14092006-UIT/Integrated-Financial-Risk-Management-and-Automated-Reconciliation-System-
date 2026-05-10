from datetime import datetime
from typing import Any, Dict, Optional
from uuid import uuid4

from ..schemas.reviews import ReviewCreate
from ...core.duckdb_manager import transaction


class ReviewService:
    def apply_review(self, conn, tx_id: str, review: ReviewCreate) -> Dict[str, Any]:
        review_id = uuid4().hex
        created_at = datetime.utcnow()
        actor_role = review.actor_role.upper()
        action = review.action.upper()
        status = self._map_status(actor_role, action)

        with transaction(conn):
            conn.execute(
                """
                INSERT INTO reviews (id, tx_id, actor_role, action, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [review_id, tx_id, actor_role, action, review.note, created_at],
            )
            if status:
                conn.execute(
                    "UPDATE transactions SET status = ? WHERE id = ?", [status, tx_id]
                )

        return {
            "id": review_id,
            "tx_id": tx_id,
            "actor_role": actor_role,
            "action": action,
            "note": review.note,
            "created_at": created_at.isoformat(),
        }

    def _map_status(self, actor_role: str, action: str) -> Optional[str]:
        mapping = {
            ("ANALYST", "CLEAR"): "ANALYST_CLEARED",
            ("ANALYST", "ESCALATE"): "ANALYST_ESCALATED",
            ("CFO", "MONITOR"): "CFO_DECISIONED",
            ("CFO", "BLOCK"): "CFO_DECISIONED",
            ("CFO", "EXPORT"): "CFO_DECISIONED",
            ("CFO", "CLOSE"): "CLOSED",
        }
        return mapping.get((actor_role, action))
