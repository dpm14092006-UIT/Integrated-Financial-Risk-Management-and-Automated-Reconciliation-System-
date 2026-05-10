from datetime import datetime
from typing import Any, Dict, List


class ScoringService:
    def score(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        oracle = payload.get("is_laundering_oracle")
        reasons: List[str] = []
        missing_fields: List[str] = []

        for field in [
            "sender_account",
            "receiver_account",
            "amount",
            "currency",
            "reference",
        ]:
            value = payload.get(field)
            if value is None or value == "":
                missing_fields.append(field)

        if oracle is True:
            aml_score = 95
            risk_level = "CRITICAL"
            reasons.append("oracle_is_laundering")
        elif oracle is False:
            aml_score = 10
            risk_level = "LOW"
            reasons.append("oracle_clean")
            if missing_fields:
                risk_level = "MEDIUM"
                reasons.append("missing_fields")
        else:
            aml_score = 35
            risk_level = "MEDIUM"
            reasons.append("oracle_missing")

        anomaly_score = 10
        amount = payload.get("amount") or 0
        if amount and amount > 1_000_000:
            anomaly_score += 40
            reasons.append("amount_high")
        if not payload.get("reference"):
            anomaly_score += 20
            reasons.append("reference_missing")
        if not payload.get("sender_account"):
            anomaly_score += 10
            reasons.append("sender_missing")
        if not payload.get("receiver_account"):
            anomaly_score += 10
            reasons.append("receiver_missing")
        if not payload.get("currency"):
            anomaly_score += 5
            reasons.append("currency_missing")

        anomaly_score = min(100, anomaly_score)

        if anomaly_score >= 85 and risk_level in {"LOW", "MEDIUM"}:
            risk_level = "HIGH"

        return {
            "scored_at": datetime.utcnow(),
            "aml_score_0_100": aml_score,
            "anomaly_score_0_100": anomaly_score,
            "risk_level": risk_level,
            "is_laundering_oracle": oracle,
            "reasons": {"rules": reasons, "missing_fields": missing_fields},
        }
