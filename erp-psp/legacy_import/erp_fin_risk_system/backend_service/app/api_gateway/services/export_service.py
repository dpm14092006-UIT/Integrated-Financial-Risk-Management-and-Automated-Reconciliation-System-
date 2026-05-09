import csv
import io

from .transaction_service import TransactionService
from ..schemas.filters import TransactionFilters


class ExportService:
    def __init__(self, transaction_service: TransactionService) -> None:
        self._transaction_service = transaction_service

    def export_csv(self, conn, filters: TransactionFilters) -> str:
        result = self._transaction_service.list(conn, filters, apply_pagination=False)

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "id",
                "created_at",
                "status",
                "risk_level",
                "aml_score",
                "anomaly_score",
                "amount",
                "currency",
                "sender_account",
                "receiver_account",
                "reference",
            ]
        )

        for item in result["items"]:
            risk = item.get("risk") or {}
            writer.writerow(
                [
                    item.get("id"),
                    item.get("created_at"),
                    item.get("status"),
                    risk.get("risk_level"),
                    risk.get("aml_score_0_100"),
                    risk.get("anomaly_score_0_100"),
                    item.get("amount"),
                    item.get("currency"),
                    item.get("sender_account"),
                    item.get("receiver_account"),
                    item.get("reference"),
                ]
            )

        return output.getvalue()
