from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest
import respx
from httpx import Response

from app.core.config import get_settings
from app.core.events import RiskAlertEvent
from app.services.ledger_service import record_payment_received
from app.services.reconciliation_service import run_reconciliation
from app.services.risk_service import score_transaction

from .conftest import MockPublisher, create_bank_statement, create_transaction


@pytest.mark.asyncio
async def test_single_transaction_full_pipeline(conn):
    txn = create_transaction(conn)
    entry = record_payment_received(conn, txn)
    assert entry.id is not None
    total_debit = sum(line.debit for line in entry.lines)
    total_credit = sum(line.credit for line in entry.lines)
    assert abs(total_debit - total_credit) < Decimal("0.01"), "Double-entry violated"

    create_bank_statement(conn, txn.txn_date.date())
    summary = run_reconciliation(conn, txn.txn_date.date(), txn.txn_date.date(), "VCB")
    assert summary.matched >= 1, "Reconciliation failed to match"

    settings = get_settings()
    mock_publisher = MockPublisher()
    with respx.mock:
      respx.post(f"{settings.bentoml_url}/predict").mock(
          return_value=Response(
              200,
              json=[
                  {
                      "score": 0.15,
                      "risk_level": "LOW",
                      "model_version": "v1.0.0",
                      "anomaly_score": 0.1,
                      "lgbm_score": 0.12,
                      "feature_weights": [
                          {"feature": "amount_log", "weight": 0.3, "value": 17.7, "direction": "neutral"}
                      ],
                  }
              ],
          )
      )
      risk_score = await score_transaction(conn, txn.id, mock_publisher, settings=settings)

    assert risk_score.score == 0.15
    assert risk_score.risk_level == "LOW"
    async with asyncio.timeout(2.0):
        event = await mock_publisher.get_last_event()
    assert event is None
    assert len(mock_publisher.events) == 0


@pytest.mark.asyncio
async def test_high_risk_triggers_sse_alert(conn):
    txn = create_transaction(conn, txn_ref="TEST-HIGH", amount=Decimal("900000000"))
    settings = get_settings()
    mock_publisher = MockPublisher()
    with respx.mock:
      respx.post(f"{settings.bentoml_url}/predict").mock(
          return_value=Response(
              200,
              json=[
                  {
                      "score": 0.9,
                      "risk_level": "CRITICAL",
                      "model_version": "v1.0.0",
                      "anomaly_score": 0.88,
                      "lgbm_score": 0.91,
                      "feature_weights": [
                          {"feature": "velocity_1h", "weight": 0.44, "value": 10, "direction": "increase_risk"}
                      ],
                  }
              ],
          )
      )
      await score_transaction(conn, txn.id, mock_publisher, settings=settings)

    async with asyncio.timeout(2.0):
        event = await mock_publisher.get_last_event()
    assert isinstance(event, RiskAlertEvent)
    assert event.risk_level == "CRITICAL"
