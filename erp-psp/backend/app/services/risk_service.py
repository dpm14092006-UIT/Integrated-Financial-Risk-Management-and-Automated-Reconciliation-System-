"""Risk scoring service — ML scoring với rule-based fallback.

Flow:
1. Thử gọi BentoML ML endpoint
2. Nếu thất bại (timeout/503/network error) → rule-based fallback scoring
3. Lưu risk_scores + xai_explanations
4. Cập nhật transaction risk_status, risk_score, risk_reason_codes
5. Publish RiskAlertEvent nếu score đạt ngưỡng HIGH của AI engine
6. Tính SLA deadline dựa trên risk level
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import logging

import duckdb
import httpx

from app.core.circuit_breaker import ai_engine_breaker
from app.core.config import Settings, get_settings
from app.core.events import RiskAlertEvent
from app.services import audit_service
from app.services import governance_service

_logger = logging.getLogger(__name__)

_MAX_BATCH_SIZE = 1000

# ── Risk thresholds (defaults; DB-backed risk_thresholds table is SSOT) ───────
# These constants are kept for backward compatibility with tests and modules
# that import them directly. New code should call ml_lifecycle_service.get_threshold().
RISK_MEDIUM_THRESHOLD = 0.85
RISK_HIGH_THRESHOLD = 0.95
RISK_CRITICAL_THRESHOLD = 0.99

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

def compute_sla_deadline(
    conn: duckdb.DuckDBPyConnection,
    risk_level: str,
    from_dt: datetime | None = None,
) -> datetime:
    """Trả về SLA deadline UTC dựa trên business policy đang active."""
    return governance_service.compute_sla_deadline(conn, risk_level, from_dt)

def _replace_transaction_values(conn: duckdb.DuckDBPyConnection, txn_id: UUID, updates: dict[str, object]) -> None:
    if not conn.execute("SELECT 1 FROM transactions WHERE id = ?", [str(txn_id)]).fetchone():
        return
    if not updates:
        return

    normalized: dict[str, object] = {}
    for k, v in updates.items():
        if isinstance(v, datetime) and v.tzinfo is not None and type(v.tzinfo) is not timezone:
            normalized[k] = v.astimezone(timezone.utc)
        else:
            normalized[k] = v

    assignments = ", ".join(f"{column} = ?" for column in normalized)
    conn.execute(
        f"UPDATE transactions SET {assignments} WHERE id = ?",
        [*normalized.values(), str(txn_id)],
    )


# ── PUBLIC API ────────────────────────────────────────────────────────────────

async def score_transaction(
    conn: duckdb.DuckDBPyConnection,
    txn_id: UUID,
    publisher,
    settings: Settings | None = None,
) -> RiskScoreResult:
    """Score một transaction. Fallback sang rule-based nếu ML engine down."""
    results = await score_transactions_batch(conn, [txn_id], publisher, settings)
    return results[0]


async def score_transactions_batch(
    conn: duckdb.DuckDBPyConnection,
    txn_ids: list[UUID],
    publisher,
    settings: Settings | None = None,
) -> list[RiskScoreResult]:
    """Score nhiều transaction bằng một request AI engine và một lượt persist."""
    if not txn_ids:
        return []

    settings = settings or get_settings()
    policy = governance_service.get_active_risk_policy(conn)
    txns_by_id = _get_transactions(conn, txn_ids)
    txns = [txns_by_id[str(txn_id)] for txn_id in txn_ids if str(txn_id) in txns_by_id]
    if len(txns) != len(txn_ids):
        missing = [str(txn_id) for txn_id in txn_ids if str(txn_id) not in txns_by_id]
        raise ValueError(f"Transaction not found: {', '.join(missing)}")

    if len(txn_ids) > _MAX_BATCH_SIZE:
        raise ValueError(f"Batch size {len(txn_ids)} exceeds max {_MAX_BATCH_SIZE}")

    is_fallback = False
    if not ai_engine_breaker.allow_request():
        _logger.warning("Circuit breaker OPEN — skipping ML engine, using fallback")
        payloads = [
            _rule_based_score(
                txn,
                _parse_reason_codes(txn.get("risk_reason_codes")),
                policy=policy,
            )
            for txn in txns
        ]
        is_fallback = True
    else:
        try:
            timeout = httpx.Timeout(15.0, connect=2.0)
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(f"{settings.bentoml_url}/predict", json=txns)
                response.raise_for_status()
                payloads = response.json()
            if not isinstance(payloads, list) or len(payloads) != len(txns):
                raise ValueError("AI engine returned mismatched batch response")
            ai_engine_breaker.record_success()
        except Exception as exc:
            ai_engine_breaker.record_failure()
            _logger.warning("ML engine unavailable for batch (%r), using rule-based fallback", exc)
            payloads = [
                _rule_based_score(
                    txn,
                    _parse_reason_codes(txn.get("risk_reason_codes")),
                    policy=policy,
                )
                for txn in txns
            ]
            is_fallback = True

    results: list[RiskScoreResult] = []
    for txn_id, txn, raw_payload in zip(txn_ids, txns, payloads, strict=True):
        existing_reason_codes = _parse_reason_codes(txn.get("risk_reason_codes"))
        engine_risk_level = str(dict(raw_payload).get("risk_level") or "")
        payload = _apply_business_risk_overlay(
            txn,
            dict(raw_payload),
            existing_reason_codes,
            policy=policy,
        )
        score = float(payload["score"])
        policy_risk_level, policy_version = governance_service.score_to_risk_level(conn, score)
        risk_level = _max_risk_level(policy_risk_level, engine_risk_level or str(payload.get("risk_level") or policy_risk_level))
        reason_codes: list[str] = list(payload.get("reason_codes", []))
        for code in existing_reason_codes:
            if code not in reason_codes:
                reason_codes.append(code)

        risk_id = uuid4()
        scored_at = datetime.now(timezone.utc)
        conn.execute(
            """
            INSERT INTO risk_scores (
                id, transaction_id, score, ml_score, rule_score,
                risk_level, reason_codes, model_version, is_fallback, scored_at, policy_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                str(risk_id), str(txn_id), score,
                float(payload.get("lgbm_score", 0)) if not is_fallback else None,
                score if is_fallback else None,
                risk_level,
                json.dumps(reason_codes),
                payload.get("model_version", "fallback" if is_fallback else "unknown"),
                is_fallback, scored_at,
                policy_version,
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

        _replace_transaction_values(
            conn,
            txn_id,
            {
                "risk_score": score,
                "risk_status": _score_to_risk_status(score, risk_level),
                **_workflow_for_risk_level(risk_level),
                "risk_reason_codes": json.dumps(reason_codes),
                "sla_deadline": compute_sla_deadline(conn, risk_level, scored_at),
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
            lgbm_score=float(payload.get("lgbm_score", 0)),
            catboost_score=float(payload.get("catboost_score", 0)),
            feature_weights=list(payload.get("feature_weights", [])),
            is_fallback=is_fallback,
            reason_codes=reason_codes,
        )
        results.append(result)

        if result.risk_level in {"HIGH", "CRITICAL"}:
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

    return results


# ── RULE-BASED FALLBACK ───────────────────────────────────────────────────────

def _thresholds(policy: dict[str, object] | None = None) -> tuple[float, float, float]:
    policy = policy or governance_service._DEFAULT_POLICY
    return float(policy["low_max"]), float(policy["medium_max"]), float(policy["high_max"])


def _rule_based_score(txn: dict, existing_codes: list[str], *, policy: dict[str, object] | None = None) -> dict:
    """
    Rule-based scoring khi ML engine không available.
    Dựa trên: amount thresholds, channel risk, pre-screen codes, existing flags.
    """
    score = 0.0
    reason_codes: list[str] = list(existing_codes)
    medium_threshold, high_threshold, critical_threshold = _thresholds(policy)

    # Pre-screen đã block → score cao ngay
    pre_screen = txn.get("pre_screen_result", "PROCEED")
    if pre_screen == "BLOCK":
        score = max(score, high_threshold)
        reason_codes.append("PRE_SCREEN_BLOCKED")
    elif pre_screen == "REVIEW":
        score = max(score, 0.55)

    # Blacklist / sanction codes đã có → CRITICAL
    critical_codes = {
        "BLACKLIST_INTERNAL_BLACKLIST", "BLACKLIST_OFAC",
        "BLACKLIST_UN_SANCTIONS", "BLACKLIST_EU_SANCTIONS",
    }
    if any(c in critical_codes for c in existing_codes):
        score = max(score, critical_threshold)

    # High value alert từ pre-screen
    if "HIGH_VALUE_ALERT" in existing_codes:
        score = max(score, medium_threshold)
        if "HIGH_VALUE_RULE" not in reason_codes:
            reason_codes.append("HIGH_VALUE_RULE")

    # Velocity flags
    if "VELOCITY_1H_HIGH" in existing_codes:
        score = max(score, high_threshold)
    if "VELOCITY_24H_HIGH" in existing_codes:
        score = max(score, medium_threshold)
    if "ROUND_AMOUNT_ALERT" in existing_codes:
        score = max(score, medium_threshold)
        if "STRUCTURING_HEURISTIC" not in reason_codes:
            reason_codes.append("STRUCTURING_HEURISTIC")

    # Amount-based heuristics (VND)
    amount = float(txn.get("amount", 0))
    currency = txn.get("currency", "VND")
    if currency == "VND":
        if amount >= 20_000_000_000:
            score = max(score, critical_threshold)
            if "EXTREME_VALUE" not in reason_codes:
                reason_codes.append("EXTREME_VALUE")
        elif amount >= 10_000_000_000:
            score = max(score, high_threshold)
            if "VERY_HIGH_VALUE" not in reason_codes:
                reason_codes.append("VERY_HIGH_VALUE")
        elif amount >= 1_000_000_000:
            score = max(score, medium_threshold)
            if "HIGH_VALUE" not in reason_codes:
                reason_codes.append("HIGH_VALUE")

    # Channel risk
    channel = txn.get("channel", "")
    if channel in ("CRYPTO", "SWIFT"):
        score = max(score, medium_threshold)
        if "HIGH_RISK_CHANNEL" not in reason_codes:
            reason_codes.append("HIGH_RISK_CHANNEL")

    # Fallback baseline nếu không có signal nào
    if score == 0.0:
        score = 0.05

    risk_level = _score_to_risk_level(score, policy=policy)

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


def _apply_business_risk_overlay(
    txn: dict,
    payload: dict,
    existing_codes: list[str],
    *,
    policy: dict[str, object] | None = None,
) -> dict:
    """Apply deterministic fintech risk floors after ML scoring so obvious signals are not under-classified."""
    adjusted = dict(payload)
    score = float(adjusted.get("score", 0.0))
    reason_codes: list[str] = list(adjusted.get("reason_codes", []))
    medium_threshold, high_threshold, critical_threshold = _thresholds(policy)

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
        raise_to(critical_threshold, "SANCTIONS_OR_BLACKLIST")

    if currency == "VND":
        if amount >= 20_000_000_000:
            raise_to(critical_threshold, "EXTREME_VALUE_VND")
        elif amount >= 10_000_000_000:
            raise_to(high_threshold, "VERY_HIGH_VALUE_VND")
        elif amount >= 5_000_000_000:
            raise_to(medium_threshold, "HIGH_VALUE_VND")
        elif amount >= 1_000_000_000:
            raise_to(medium_threshold, "HIGH_VALUE_VND")
    else:
        if amount >= 250_000:
            raise_to(high_threshold, "EXTREME_VALUE_FX")
        elif amount >= 100_000:
            raise_to(medium_threshold, "HIGH_VALUE_FX")

    if channel == "CRYPTO" and is_cross_border:
        raise_to(high_threshold, "CRYPTO_CROSS_BORDER")
    elif channel == "CRYPTO":
        raise_to(medium_threshold, "HIGH_RISK_CHANNEL")

    if fan_out_ratio >= 0.75:
        raise_to(high_threshold, "FAN_OUT_PATTERN")
    elif fan_out_ratio >= 0.55:
        raise_to(medium_threshold, "ELEVATED_FAN_OUT")

    if bank_pair_freq >= 8:
        raise_to(medium_threshold, "UNUSUAL_BANK_PAIR_FREQUENCY")

    if scenario in {"ROUND_AMOUNT", "UNUSUAL_TIME"}:
        raise_to(medium_threshold, f"SCENARIO_{scenario}")

    adjusted["score"] = round(score, 4)
    adjusted["risk_level"] = _score_to_risk_level(score, policy=policy)
    adjusted["reason_codes"] = reason_codes
    return adjusted


# ── PRIVATE HELPERS ───────────────────────────────────────────────────────────

def _get_transaction(conn: duckdb.DuckDBPyConnection, txn_id: UUID) -> dict:
    txns = _get_transactions(conn, [txn_id])
    txn = txns.get(str(txn_id))
    if txn is None:
        raise ValueError(f"Transaction not found: {txn_id}")
    return txn


def _get_transactions(conn: duckdb.DuckDBPyConnection, txn_ids: list[UUID]) -> dict[str, dict]:
    if not txn_ids:
        return {}
    placeholders = ", ".join("?" for _ in txn_ids)
    rows = conn.execute(
        f"""
        SELECT id, txn_ref, txn_date, amount, currency, channel, direction,
               counterparty_bank, counterparty_account, raw_payload,
               pre_screen_result, risk_reason_codes, merchant_code
        FROM transactions
        WHERE id IN ({placeholders})
        """
        ,
        [str(txn_id) for txn_id in txn_ids],
    ).fetchall()
    txns: dict[str, dict] = {}
    for row in rows:
        txn_data = {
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
        # Compute aggregates from the SAME DB connection that runs ML scoring,
        # ensuring single source of truth (no DATABASE_PATH drift in ai-engine).
        aggs = _compute_runtime_aggregates(conn, txn_data)
        txn_data.update(aggs)
        txns[str(row[0])] = txn_data
    return txns


def _compute_runtime_aggregates(conn: duckdb.DuckDBPyConnection, txn: dict) -> dict:
    """Compute the 10 aggregate features the ML model expects.

    Backend computes these from its own DuckDB connection and passes them
    along in the predict payload. This eliminates the train/serve skew where
    ai-engine.v4_runtime would query DuckDB itself (requiring DATABASE_PATH)
    and silently return zeros when unset.
    """
    import math
    sender_key = txn.get("counterparty_account") or txn.get("merchant_code")
    receiver_key = txn.get("merchant_code") or txn.get("counterparty_account")
    timestamp = txn.get("txn_date")
    amount = float(txn.get("amount", 0) or 0)
    counterparty_bank = txn.get("counterparty_bank")

    defaults = {
        "sender_activity": 0.0, "sender_avg_log": 0.0, "sender_zscore": 0.0,
        "receiver_activity": 0.0, "bank_pair_freq": 0.0,
        "txn_count_1h": 0.0, "txn_count_24h": 0.0,
        "fan_out_ratio": 0.0, "circular_flag": 0.0,
        "amount_percentile_bank": 0.0,
    }
    if not sender_key or not timestamp:
        return defaults

    try:
        row = conn.execute(
            """
            SELECT
              COUNT(*) FILTER (WHERE merchant_code = ? OR counterparty_account = ?) AS sender_count,
              AVG(amount) FILTER (WHERE merchant_code = ? OR counterparty_account = ?) AS sender_avg,
              STDDEV_POP(amount) FILTER (WHERE merchant_code = ? OR counterparty_account = ?) AS sender_std,
              COUNT(*) FILTER (WHERE merchant_code = ? OR counterparty_account = ?) AS receiver_count,
              COUNT(*) FILTER (WHERE counterparty_bank = ?) AS bank_count,
              COUNT(*) FILTER (
                WHERE (merchant_code = ? OR counterparty_account = ?)
                  AND txn_date BETWEEN CAST(? AS TIMESTAMP) - INTERVAL '1 hour'
                                   AND CAST(? AS TIMESTAMP)
              ) AS txn_count_1h,
              COUNT(*) FILTER (
                WHERE (merchant_code = ? OR counterparty_account = ?)
                  AND txn_date BETWEEN CAST(? AS TIMESTAMP) - INTERVAL '24 hour'
                                   AND CAST(? AS TIMESTAMP)
              ) AS txn_count_24h,
              COUNT(DISTINCT COALESCE(counterparty_account, merchant_code)) FILTER (
                WHERE (merchant_code = ? OR counterparty_account = ?)
                  AND txn_date BETWEEN CAST(? AS TIMESTAMP) - INTERVAL '24 hour'
                                   AND CAST(? AS TIMESTAMP)
              ) AS unique_recipients,
              BOOL_OR(
                merchant_code = ? AND counterparty_account = ?
                AND txn_date BETWEEN CAST(? AS TIMESTAMP) - INTERVAL '48 hour'
                                 AND CAST(? AS TIMESTAMP)
              ) AS circular_flag,
              SUM(CASE WHEN counterparty_bank = ? AND amount <= ? THEN 1 ELSE 0 END) AS bank_amount_le_count
            FROM transactions
            """,
            [
                sender_key, sender_key,
                sender_key, sender_key,
                sender_key, sender_key,
                receiver_key, receiver_key,
                counterparty_bank,
                sender_key, sender_key, timestamp, timestamp,
                sender_key, sender_key, timestamp, timestamp,
                sender_key, sender_key, timestamp, timestamp,
                receiver_key, sender_key, timestamp, timestamp,
                counterparty_bank, amount,
            ],
        ).fetchone()
        (
            sender_count,
            sender_avg,
            sender_std,
            receiver_count,
            bank_count,
            txn_count_1h,
            txn_count_24h,
            unique_recipients,
            circular_flag,
            bank_amount_le_count,
        ) = row
        defaults["sender_activity"] = math.log1p(int(sender_count or 0))
        defaults["sender_avg_log"] = math.log1p(max(float(sender_avg or 0.0), 0.0))
        z = (amount - float(sender_avg or 0.0)) / max(float(sender_std or 1.0), 1.0)
        defaults["sender_zscore"] = max(-10.0, min(10.0, z))
        defaults["receiver_activity"] = math.log1p(int(receiver_count or 0))

        if counterparty_bank:
            defaults["bank_pair_freq"] = math.log1p(int(bank_count or 0))

        defaults["txn_count_1h"] = float(txn_count_1h or 0)
        defaults["txn_count_24h"] = float(txn_count_24h or 0)
        unique_recipients = int(unique_recipients or 0)
        defaults["fan_out_ratio"] = max(0.0, min(1.0,
            unique_recipients / max(defaults["txn_count_24h"], 1.0)))

        defaults["circular_flag"] = float(bool(circular_flag))

        if counterparty_bank:
            total = int(bank_count or 0)
            defaults["amount_percentile_bank"] = max(0.0, min(1.0,
                (int(bank_amount_le_count or 0) / total) if total else 0.0))
    except Exception:
        pass

    return defaults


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


def _score_to_risk_level(score: float, *, policy: dict[str, object] | None = None) -> str:
    medium_threshold, high_threshold, critical_threshold = _thresholds(policy)
    if score >= critical_threshold:
        return "CRITICAL"
    if score >= high_threshold:
        return "HIGH"
    if score >= medium_threshold:
        return "MEDIUM"
    return "LOW"


def _max_risk_level(*levels: str) -> str:
    order = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
    normalized = [str(level or "LOW").upper() for level in levels]
    return max(normalized, key=lambda level: order.get(level, 0))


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


def _workflow_for_risk_level(risk_level: str) -> dict[str, str]:
    level = risk_level.upper()
    if level == "LOW":
        return {
            "transaction_status": "COMPLETED",
            "workflow_status": "RESOLVED",
            "compliance_status": "NOT_APPLICABLE",
        }
    if level == "MEDIUM":
        return {
            "transaction_status": "ON_HOLD",
            "workflow_status": "IN_WORKLIST",
            "compliance_status": "NOT_APPLICABLE",
        }
    if level == "CRITICAL":
        return {
            "transaction_status": "ON_HOLD",
            "workflow_status": "COMPLIANCE_REVIEW",
            "compliance_status": "FLAGGED",
        }
    return {
        "transaction_status": "ON_HOLD",
        "workflow_status": "CFO_REVIEW",
        "compliance_status": "FLAGGED",
    }
