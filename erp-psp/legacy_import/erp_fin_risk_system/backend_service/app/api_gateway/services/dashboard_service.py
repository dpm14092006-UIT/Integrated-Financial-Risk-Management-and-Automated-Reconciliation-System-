from typing import Dict


class DashboardService:
    def summary(self, conn) -> Dict[str, Dict[str, int]]:
        status_counts = {
            row[0]: row[1]
            for row in conn.execute(
                """
                SELECT status, COUNT(*)
                FROM transactions
                WHERE is_deleted IS NULL OR is_deleted = FALSE
                GROUP BY status
                """
            ).fetchall()
        }

        risk_counts = {
            row[0]: row[1]
            for row in conn.execute(
                """
                SELECT r.risk_level, COUNT(*)
                FROM risk_scores r
                JOIN transactions t ON t.id = r.tx_id
                WHERE t.is_deleted IS NULL OR t.is_deleted = FALSE
                GROUP BY r.risk_level
                """
            ).fetchall()
        }

        return {"status_counts": status_counts, "risk_counts": risk_counts}
