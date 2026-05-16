from app.api.v1.transactions import _risk_level_from_score
from app.services.risk_service import _score_to_risk_level


def test_backend_and_transaction_api_use_ai_engine_thresholds() -> None:
    cases = [
        (0.8499, "LOW"),
        (0.85, "MEDIUM"),
        (0.9499, "MEDIUM"),
        (0.95, "HIGH"),
        (0.9899, "HIGH"),
        (0.99, "CRITICAL"),
    ]

    for score, expected in cases:
        assert _score_to_risk_level(score) == expected
        assert _risk_level_from_score(score) == expected
