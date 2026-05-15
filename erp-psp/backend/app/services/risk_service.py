"""Risk scoring service — ML scoring với rule-based fallback.

Flow:
1. Thử gọi BentoML ML endpoint
2. Nếu thất bại (timeout/503/network error) → rule-based fallback scoring
3. Lưu risk_scores + xai_explanations
4. Cập nhật transaction risk_status, risk_score, risk_reason_codes
5. Publish RiskAlertEvent nếu score > 0.6
6. Tính SLA deadline dựa trên risk level
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import duckdb
import httpx

from app.core.config import Settings, get_settings
from app.core.events import RiskAlertEvent
from app.services import audit_service


@dataclass(frozen=True)
class RiskScoreResult:
    id: UUID
    transaction_id: UUID
    score: float
    risk_level: str
    model_version: str
    anomaly_score: float
    lgbm_score: float
    catboost_score: float
    feature_weights: list[dict]
    is_fallback: bool = False
    reason_codes: list[str] = field(default_factory=list)


# ── SLA config per risk level ─────────────────────────────────────────────────

_SLA_HOURS: dict[str, int] = {
    "CRITICAL": 1,
    "HIGH":     4,
    "MEDIUM":   24,
    "LOW":      72,
}


def compute_sla_deadline(risk_level: str, from_dt: datetime | None = None) -> datetime:
    """Trả về SLA deadline UTC dựa trên risk level."""
    base = from_dt or datetime.now(timezone.utc)
    hours = _SLA_HOURS.get(risk_level.upper(), 72)
    return base + timedelta(hours=hours)

def _replace_transaction_values(conn: duckdb.DuckDBPyConnection, txn_id: UUID, updates: dict[str, object]) -> None:
    cursor = conn.execute("SELECT * FROM transactions WHERE id = ?", [str(txn_id)])
    columns = [column[0] for column in cursor.description]
    row = cursor.fetchone()
    if not row:
        return

    values = dict(zip(columns, row))
    values.update(updates)

    for k, v in values.items():
        if isinstance(v, datetime) and v.tzinfo is not None and type(v.tzinfo) is not timezone:
            values[k] = v.astimezone(timezone.utc)

    placeholders = ", ".join("?" for _ in columns)
    conn.execute("DELETE FROM transactions WHERE id = ?", [str(txn_id)])
    conn.execute(
        f"INSERT INTO transactions ({', '.join(columns)}) VALUES ({placeholders})",
        [values[column] for column in columns],
    )


# ── PUBLIC API ────────────────────────────────────────────────────────────────

async def score_transaction(
    conn: duckdb.DuckDBPyConnection,
    txn_id: UUID,
    publisher,
    settings: Settings | None = None,
) -> RiskScoreResult:
    """Score một transaction. Fallback sang rule-based nếu ML engine down."""
    settings = settings or get_settings()
    txn = _get_transaction(conn, txn_id)

    # Lấy pre_screen_result từ transaction để đưa vào reason codes
    pre_screen_result = txn.get("pre_screen_result", "PROCEED")
    existing_reason_codes: list[str] = _parse_reason_codes(txn.get("risk_reason_codes"))

    payload: dict
    is_fallback = False

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                f"{settings.bentoml_url}/predict",
                json=[txn],
            )
            response.raise_for_status()
            payload = response.json()[0]
    except Exception as exc:
        print(f"[RISK] ML engine unavailable ({exc!r}), using rule-based fallback", file=sys.stderr)
        payload = _rule_based_score(txn, existing_reason_codes)
        is_fallback = True

    payload = _apply_business_risk_overlay(txn, payload, existing_reason_codes)
    score = float(payload["score"])
    risk_level = str(payload["risk_level"])
    reason_codes: list[str] = list(payload.get("reason_codes", []))

    # Merge reason codes từ pre-screening vào ML result
    for code in existing_reason_codes:
        if code not in reason_codes:
            reason_codes.append(code)

    risk_id = uuid4()
    scored_at = datetime.now(timezone.utc)

    conn.execute(
        """
        INSERT INTO risk_scores (
            id, transaction_id, score, ml_score, rule_score,
            risk_level, reason_codes, model_version, is_fallback, scored_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            str(risk_id), str(txn_id), score,
            float(payload.get("lgbm_score", 0)) if not is_fallback else None,
            score if is_fallback else None,
            risk_level,
            json.dumps(reason_codes),
            payload.get("model_version", "fallback" if is_fallback else "unknown"),
            is_fallback, scored_at,
        ],
    )

    conn.execute(
        """
        INSERT INTO xai_explanations (
            id, risk_score_id, feature_weights, attention_masks, explanation_text, created_at
        ) VALUES (?, ?, ?, '[]', ?, ?)
        """,
        [
            str(uuid4()), str(risk_id),
            json.dumps(payload.get("feature_weights", [])),
            payload.get("explanation_text", "Rule-based fallback scoring." if is_fallback else "ML scoring."),
            scored_at,
        ],
    )

    # Tính SLA deadline
    sla_deadline = compute_sla_deadline(risk_level, scored_at)

    # Cập nhật transaction với risk results
    _replace_transaction_values(
        conn,
        txn_id,
        {
            "risk_score": score,
            "risk_status": _score_to_risk_status(score, risk_level),
            "risk_reason_codes": json.dumps(reason_codes),
            "sla_deadline": sla_deadline,
        },
    )

    audit_service.log(
        conn,
        entity_type="transaction",
        entity_id=txn_id,
        action="UPDATE",
        performed_by="risk_engine",
        field_name="risk_score",
        old_value=None,
        new_value=f"{score:.4f} ({risk_level})" + (" [FALLBACK]" if is_fallback else ""),
        reason=", ".join(reason_codes) if reason_codes else None,
    )

    result = RiskScoreResult(
        id=risk_id,
        transaction_id=txn_id,
        score=score,
        risk_level=risk_level,
        model_version=payload.get("model_version", "fallback" if is_fallback else "unknown"),
        anomaly_score=float(payload.get("anomaly_score", 0)),
        lgbm_score=float(payload.get("lgbm_score", 0)),   # chỉ dùng trong response, không lưu riêng
        catboost_score=float(payload.get("catboost_score", 0)),
        feature_weights=list(payload.get("feature_weights", [])),
        is_fallback=is_fallback,
        reason_codes=reason_codes,
    )

    if result.score > 0.6:
        await publisher.publish(
            RiskAlertEvent(
                transaction_id=str(txn_id),
                risk_score=result.score,
                risk_level=result.risk_level,
                amount=Decimal(str(txn["amount"])),
                currency=txn["currency"],
                xai_summary=result.feature_weights[:3],
            )
        )

    return result


# ── RULE-BASED FALLBACK ───────────────────────────────────────────────────────

def _rule_based_score(txn: dict, existing_codes: list[str]) -> dict:
    """
    Rule-based scoring khi ML engine không available.
    Dựa trên: amount thresholds, channel risk, pre-screen codes, existing flags.
    """
    score = 0.0
    reason_codes: list[str] = list(existing_codes)

    # Pre-screen đã block → score cao ngay
    pre_screen = txn.get("pre_screen_result", "PROCEED")
    if pre_screen == "BLOCK":
        score = max(score, 0.95)
        reason_codes.append("PRE_SCREEN_BLOCKED")
    elif pre_screen == "REVIEW":
        score = max(score, 0.55)

    # Blacklist / sanction codes đã có → CRITICAL
    critical_codes = {
        "BLACKLIST_INTERNAL_BLACKLIST", "BLACKLIST_OFAC",
        "BLACKLIST_UN_SANCTIONS", "BLACKLIST_EU_SANCTIONS",
    }
    if any(c in critical_codes for c in existing_codes):
        score = max(score, 0.95)

    # High value alert từ pre-screen
    if "HIGH_VALUE_ALERT" in existing_codes:
        score = max(score, 0.45)
        if "HIGH_VALUE_RULE" not in reason_codes:
            reason_codes.append("HIGH_VALUE_RULE")

    # Velocity flags
    if "VELOCITY_1H_HIGH" in existing_codes:
        score = max(score, 0.60)
    if "VELOCITY_24H_HIGH" in existing_codes:
        score = max(score, 0.50)
    if "ROUND_AMOUNT_ALERT" in existing_codes:
        score = max(score, 0.35)
        if "STRUCTURING_HEURISTIC" not in reason_codes:
            reason_codes.append("STRUCTURING_HEURISTIC")

    # Amount-based heuristics (VND)
    amount = float(txn.get("amount", 0))
    currency = txn.get("currency", "VND")
    if currency == "VND":
        if amount >= 5_000_000_000:      # ≥ 5 tỷ
            score = max(score, 0.70)
            if "VERY_HIGH_VALUE" not in reason_codes:
                reason_codes.append("VERY_HIGH_VALUE")
        elif amount >= 1_000_000_000:    # ≥ 1 tỷ
            score = max(score, 0.45)

    # Channel risk
    channel = txn.get("channel", "")
    if channel in ("CRYPTO", "SWIFT"):
        score = max(score, 0.35)
        if "HIGH_RISK_CHANNEL" not in reason_codes:
            reason_codes.append("HIGH_RISK_CHANNEL")

    # Fallback baseline nếu không có signal nào
    if score == 0.0:
        score = 0.05

    risk_level = _score_to_risk_level(score)

    return {
        "score": round(score, 4),
        "risk_level": risk_level,
        "model_version": "rule_based_v1",
        "anomaly_score": 0.0,
        "lgbm_score": 0.0,
        "catboost_score": 0.0,
        "feature_weights": [{"feature": code, "weight": 1.0} for code in reason_codes],
        "reason_codes": reason_codes,
        "explanation_text": f"Rule-based fallback: {', '.join(reason_codes) or 'no flags'}",
    }


def _apply_business_risk_overlay(txn: dict, payload: dict, existing_codes: list[str]) -> dict:
    """Apply deterministic fintech risk floors after ML scoring so obvious signals are not under-classified."""
    adjusted = dict(payload)
    score = float(adjusted.get("score", 0.0))
    reason_codes: list[str] = list(adjusted.get("reason_codes", []))

    def add_reason(code: str) -> None:
        if code not in reason_codes:
            reason_codes.append(code)

    def raise_to(floor: float, code: str) -> None:
        nonlocal score
        if score < floor:
            score = floor
        add_reason(code)

    amount = float(txn.get("amount", 0) or 0)
    currency = str(txn.get("currency", "VND") or "VND").upper()
    channel = str(txn.get("channel", "") or "").upper()
    raw_payload = _parse_raw_payload(txn.get("raw_payload"))
    is_cross_border = bool(raw_payload.get("is_cross_border"))
    fan_out_ratio = _as_float(raw_payload.get("fan_out_ratio"))
    bank_pair_freq = _as_float(raw_payload.get("bank_pair_freq"))
    scenario = str(raw_payload.get("scenario", "") or "").upper()

    critical_codes = {
        "BLACKLIST_INTERNAL_BLACKLIST",
        "BLACKLIST_OFAC",
        "BLACKLIST_UN_SANCTIONS",
        "BLACKLIST_EU_SANCTIONS",
        "SANCTIONS_HIT",
    }
    if any(code in critical_codes for code in existing_codes) or scenario in {"SANCTIONS_HIT", "BLACKLIST_HIT"}:
        raise_to(0.92, "SANCTIONS_OR_BLACKLIST")

    if currency == "VND":
        if amount >= 10_000_000_000:
            raise_to(0.88, "EXTREME_VALUE_VND")
        elif amount >= 5_000_000_000:
            raise_to(0.72, "VERY_HIGH_VALUE_VND")
        elif amount >= 1_000_000_000:
            raise_to(0.45, "HIGH_VALUE_VND")
    else:
        if amount >= 250_000:
            raise_to(0.88, "EXTREME_VALUE_FX")
        elif amount >= 100_000:
            raise_to(0.68, "HIGH_VALUE_FX")

    if channel == "CRYPTO" and is_cross_border:
        raise_to(0.86, "CRYPTO_CROSS_BORDER")
    elif channel == "CRYPTO":
        raise_to(0.55, "HIGH_RISK_CHANNEL")

    if fan_out_ratio >= 0.75:
        raise_to(0.82, "FAN_OUT_PATTERN")
    elif fan_out_ratio >= 0.55:
        raise_to(0.62, "ELEVATED_FAN_OUT")

    if bank_pair_freq >= 8:
        raise_to(0.66, "UNUSUAL_BANK_PAIR_FREQUENCY")

    if scenario in {"ROUND_AMOUNT", "UNUSUAL_TIME"}:
        raise_to(0.38, f"SCENARIO_{scenario}")

    adjusted["score"] = round(score, 4)
    adjusted["risk_level"] = _score_to_risk_level(score)
    adjusted["reason_codes"] = reason_codes
    return adjusted


# ── PRIVATE HELPERS ───────────────────────────────────────────────────────────

def _get_transaction(conn: duckdb.DuckDBPyConnection, txn_id: UUID) -> dict:
    row = conn.execute(
        """
        SELECT id, txn_ref, txn_date, amount, currency, channel, direction,
               counterparty_bank, counterparty_account, raw_payload,
               pre_screen_result, risk_reason_codes, merchant_code
        FROM transactions
        WHERE id = ?
        """,
        [str(txn_id)],
    ).fetchone()
    if row is None:
        raise ValueError(f"Transaction not found: {txn_id}")
    return {
        "transaction_id": str(row[0]),
        "txn_ref":             row[1],
        "txn_date":            row[2].isoformat() if hasattr(row[2], "isoformat") else str(row[2]),
        "amount":              float(row[3]),
        "currency":            row[4],
        "channel":             row[5],
        "direction":           row[6],
        "counterparty_bank":   row[7],
        "counterparty_account":row[8],
        "raw_payload":         row[9],
        "pre_screen_result":   row[10] or "PROCEED",
        "risk_reason_codes":   row[11],
        "merchant_code":       row[12],
    }


def _parse_reason_codes(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


def _parse_raw_payload(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _as_float(value: object) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _score_to_risk_level(score: float) -> str:
    if score >= 0.85:
        return "CRITICAL"
    if score >= 0.60:
        return "HIGH"
    if score >= 0.35:
        return "MEDIUM"
    return "LOW"


def _score_to_risk_status(score: float, risk_level: str) -> str:
    """Chuyển đổi sang risk_status cho transaction."""
    level = risk_level.upper() if risk_level else _score_to_risk_level(score)
    mapping = {
        "CRITICAL": "UNDER_REVIEW",
        "HIGH":     "UNDER_REVIEW",
        "MEDIUM":   "UNDER_REVIEW",
        "LOW":      "SCORED",
    }
    return mapping.get(level, "SCORED")

