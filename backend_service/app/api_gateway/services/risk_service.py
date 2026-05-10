from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import duckdb
import httpx

from ..schemas.risk import (
    FeatureWeight,
    RiskAlertEvent,
    RiskPrediction,
    RiskScoreOut,
    TransactionInput,
    XAIExplanationOut,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# BentoML call
# ---------------------------------------------------------------------------

async def score_transaction(
    conn: duckdb.DuckDBPyConnection,
    transaction_id: str,
    bentoml_url: str,
    publisher=None,
) -> RiskScoreOut:
    txn = _get_transaction(conn, transaction_id)
    if txn is None:
        raise ValueError(f"Transaction {transaction_id} not found")

    txn_input = TransactionInput(
        tx_id=str(txn["id"]),
        sender_account=txn.get("sender_account"),
        receiver_account=txn.get("receiver_account"),
        amount=float(txn.get("amount") or 0),
        currency=txn.get("currency"),
        reference=txn.get("reference"),
        is_laundering_oracle=txn.get("is_laundering_oracle"),
    )

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{bentoml_url}/predict",
            json=[txn_input.model_dump()],
        )
        response.raise_for_status()
        prediction = RiskPrediction(**response.json()[0])

    score_id = str(uuid.uuid4())
    scored_at = _utcnow()

    aml_score = int(prediction.score * 100)
    anomaly_score = int(prediction.score * 100)

    conn.execute(
        """
        INSERT INTO risk_scores
            (id, tx_id, scored_at, aml_score_0_100, anomaly_score_0_100,
             score, risk_level, model_version, is_laundering_oracle, reasons_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (tx_id) DO UPDATE SET
            id = excluded.id,
            scored_at = excluded.scored_at,
            aml_score_0_100 = excluded.aml_score_0_100,
            anomaly_score_0_100 = excluded.anomaly_score_0_100,
            score = excluded.score,
            risk_level = excluded.risk_level,
            model_version = excluded.model_version,
            is_laundering_oracle = excluded.is_laundering_oracle,
            reasons_json = excluded.reasons_json
        """,
        [
            score_id,
            str(transaction_id),
            scored_at,
            aml_score,
            anomaly_score,
            prediction.score,
            prediction.risk_level,
            prediction.model_version,
            txn_input.is_laundering_oracle,
            json.dumps([fw.model_dump() for fw in prediction.feature_weights]),
        ],
    )

    _save_xai(
        conn,
        score_id=score_id,
        feature_weights=prediction.feature_weights,
        attention_masks=getattr(prediction, "attention_masks", []),
    )

    if publisher is not None and prediction.score > 0.6:
        try:
            alert = RiskAlertEvent(
                transaction_id=str(transaction_id),
                risk_score=prediction.score,
                risk_level=prediction.risk_level,
                xai_summary=prediction.feature_weights[:3],
            )
            publisher.publish({"channel": "risk.alerts", "data": alert.model_dump_json()})
        except Exception:
            pass

    return RiskScoreOut(
        id=score_id,
        tx_id=str(transaction_id),
        scored_at=scored_at,
        aml_score_0_100=aml_score,
        anomaly_score_0_100=anomaly_score,
        score=prediction.score,
        risk_level=prediction.risk_level,
        model_version=prediction.model_version,
        is_laundering_oracle=txn_input.is_laundering_oracle,
        reasons={"feature_weights": [fw.model_dump() for fw in prediction.feature_weights]},
    )


# ---------------------------------------------------------------------------
# DB reads
# ---------------------------------------------------------------------------

def get_risk_score_by_id(conn: duckdb.DuckDBPyConnection, score_id: str) -> RiskScoreOut:
    row = conn.execute(
        """
        SELECT id, tx_id, scored_at, aml_score_0_100, anomaly_score_0_100,
               score, risk_level, model_version, is_laundering_oracle, reasons_json
        FROM risk_scores
        WHERE id = ?
        """,
        [score_id],
    ).fetchone()
    if row is None:
        raise ValueError(f"RiskScore {score_id} not found")
    return _row_to_risk_score(row)


def get_risk_score_by_transaction(
    conn: duckdb.DuckDBPyConnection, transaction_id: str
) -> RiskScoreOut:
    row = conn.execute(
        """
        SELECT id, tx_id, scored_at, aml_score_0_100, anomaly_score_0_100,
               score, risk_level, model_version, is_laundering_oracle, reasons_json
        FROM risk_scores
        WHERE tx_id = ?
        ORDER BY scored_at DESC
        LIMIT 1
        """,
        [str(transaction_id)],
    ).fetchone()
    if row is None:
        raise ValueError(f"No risk score for transaction {transaction_id}")
    return _row_to_risk_score(row)


def get_xai_by_risk_score(
    conn: duckdb.DuckDBPyConnection, score_id: str
) -> XAIExplanationOut:
    row = conn.execute(
        """
        SELECT id, risk_score_id, feature_weights, attention_masks,
               explanation_text, created_at
        FROM xai_explanations
        WHERE risk_score_id = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        [score_id],
    ).fetchone()
    if row is None:
        raise ValueError(f"No XAI explanation for risk_score {score_id}")
    return XAIExplanationOut(
        id=row[0],
        risk_score_id=row[1],
        feature_weights=json.loads(row[2]),
        attention_masks=json.loads(row[3]),
        explanation_text=row[4],
        created_at=row[5],
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_transaction(conn: duckdb.DuckDBPyConnection, tx_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT id, event_ts, sender_account, receiver_account,
               amount, currency, reference, is_laundering_oracle,
               raw_payload_json
        FROM transactions
        WHERE id = ? AND is_deleted = FALSE
        """,
        [str(tx_id)],
    ).fetchone()
    if row is None:
        return None
    keys = [
        "id", "event_ts", "sender_account", "receiver_account",
        "amount", "currency", "reference", "is_laundering_oracle", "raw_payload_json",
    ]
    return dict(zip(keys, row))


def _save_xai(
    conn: duckdb.DuckDBPyConnection,
    score_id: str,
    feature_weights: list[FeatureWeight],
    attention_masks: list[float],
) -> None:
    explanation_text = generate_explanation_text(feature_weights)
    conn.execute(
        """
        INSERT INTO xai_explanations
            (id, risk_score_id, feature_weights, attention_masks, explanation_text, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            str(uuid.uuid4()),
            score_id,
            json.dumps([fw.model_dump() for fw in feature_weights]),
            json.dumps(attention_masks),
            explanation_text,
            _utcnow(),
        ],
    )


def _row_to_risk_score(row: tuple) -> RiskScoreOut:
    reasons = None
    if row[9]:
        try:
            reasons = {"feature_weights": json.loads(row[9])}
        except (json.JSONDecodeError, TypeError):
            reasons = None
    return RiskScoreOut(
        id=row[0] or "",
        tx_id=row[1],
        scored_at=row[2],
        aml_score_0_100=row[3] or 0,
        anomaly_score_0_100=row[4] or 0,
        score=row[5],
        risk_level=row[6],
        model_version=row[7],
        is_laundering_oracle=row[8],
        reasons=reasons,
    )


# ---------------------------------------------------------------------------
# XAI text generator — template-based, no LLM
# ---------------------------------------------------------------------------

_TEMPLATES: dict[str, str] = {
    "txn_count_24h":    "Tần suất bất thường: {value:.0f} giao dịch trong 24 giờ",
    "velocity_1h":      "Tốc độ cao: {value:.0f} giao dịch trong 1 giờ",
    "currency_mismatch":"Chênh lệch tiền tệ đáng ngờ (tỷ giá implied: {value:.4f})",
    "is_round_number":  "Số tiền tròn bất thường (dấu hiệu Smurfing)",
    "z_score_amount":   "Số tiền lệch {value:.1f} độ lệch chuẩn so với lịch sử",
    "fan_out_ratio":    "Fan-out ratio {value:.2f}: giao dịch phân tán đến nhiều bên",
    "circular_flag":    "Phát hiện vòng giao dịch tuần hoàn trong 48 giờ",
    "lightgbm_score":   "Mô hình LightGBM: xác suất rửa tiền {value:.1%}",
    "tabnet_score":     "Mô hình TabNet: xác suất rửa tiền {value:.1%}",
    "anomaly_score":    "Điểm bất thường (PyOD): {value:.1%}",
}


def generate_explanation_text(features: list[FeatureWeight]) -> str:
    lines: list[str] = []
    for fw in features[:4]:
        template = _TEMPLATES.get(fw.feature, "Yếu tố {feature}: {value:.4f}")
        try:
            text = template.format(feature=fw.feature, value=fw.value)
        except (KeyError, ValueError):
            text = f"Yếu tố {fw.feature}: {fw.value:.4f}"
        lines.append(f"- {text} (trọng số: {fw.weight:.1%})")
    return "\n".join(lines)
