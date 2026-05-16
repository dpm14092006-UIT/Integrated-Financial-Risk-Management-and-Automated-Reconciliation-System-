from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

import duckdb
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.dependencies import get_db, get_event_publisher
from app.core.event_publisher import EventPublisher
from app.core.rbac import Role, get_current_user, require_role
from app.services import audit_service
from app.services.pre_screening_service import screen as pre_screen
from app.services.risk_service import score_transaction, score_transactions_batch


router = APIRouter(
    prefix="/transactions",
    tags=["transactions"],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)

RISK_MEDIUM_THRESHOLD = 0.85
RISK_HIGH_THRESHOLD = 0.95
RISK_CRITICAL_THRESHOLD = 0.99


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_datetime_value(value: Any) -> Any:
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(timezone.utc)
    return value


def _rows_to_dicts(cursor: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


class TransactionCreate(BaseModel):
    txn_ref: str = Field(min_length=1, max_length=80)
    txn_date: datetime
    value_date: date | None = None
    amount: Decimal = Field(ge=0)
    currency: str = Field(min_length=1, max_length=10)
    channel: str
    direction: str
    txn_type: str = "NORMAL"
    counterparty_bank: str | None = None
    counterparty_account: str | None = None
    merchant_code: str | None = None
    transaction_status: str = "RECEIVED"
    ledger_status: str = "NONE"
    risk_status: str = "UNSCORED"
    workflow_status: str = "NONE"
    compliance_status: str = "NOT_APPLICABLE"
    risk_score: float | None = None


class TransactionUpdate(BaseModel):
    txn_ref: str | None = Field(default=None, min_length=1, max_length=80)
    txn_date: datetime | None = None
    value_date: date | None = None
    amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=1, max_length=10)
    channel: str | None = None
    direction: str | None = None
    txn_type: str | None = None
    counterparty_bank: str | None = None
    counterparty_account: str | None = None
    merchant_code: str | None = None
    transaction_status: str | None = None
    ledger_status: str | None = None
    risk_status: str | None = None
    workflow_status: str | None = None
    compliance_status: str | None = None
    risk_score: float | None = None


class TransactionImportResult(BaseModel):
    file_name: str
    imported: int
    skipped: int
    low_auto_approved: int
    medium_finance_review: int
    high_cfo_review: int
    critical_cfo_review: int
    errors: list[str] = Field(default_factory=list)
    sample_refs: list[str] = Field(default_factory=list)


def _normalize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    for key in ("currency", "channel", "direction", "txn_type", "transaction_status", "ledger_status", "risk_status", "workflow_status", "compliance_status"):
        if payload.get(key) is not None:
            payload[key] = str(payload[key]).upper()
    return payload


def _get_transaction(conn: duckdb.DuckDBPyConnection, transaction_id: str) -> dict[str, Any]:
    rows = _rows_to_dicts(
        conn.execute(
            """
            SELECT
              id, txn_ref, txn_date, value_date, amount, currency, channel, direction, txn_type,
              original_txn_ref, counterparty_bank, counterparty_account, merchant_code,
              transaction_status, ledger_status, risk_status, workflow_status, compliance_status,
              classification, pre_screen_result, risk_score, risk_reason_codes,
              sla_deadline, assigned_to, raw_payload, created_at
            FROM transactions
            WHERE id = ?
            """,
            [transaction_id],
        )
    )
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
    return rows[0]


def _ensure_transaction_mutable(transaction: dict[str, Any]) -> None:
    if transaction["ledger_status"] in {"POSTED", "REVERSED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Posted financial transactions are immutable; create a reversal or adjustment instead",
        )
    if transaction["transaction_status"] in {"COMPLETED", "CLOSED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Completed financial transactions are locked; create a reversal or adjustment instead",
        )


def _insert_transaction_row(conn: duckdb.DuckDBPyConnection, row: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO transactions (
          id, txn_ref, txn_date, value_date, amount, currency, channel, direction, txn_type,
          original_txn_ref, counterparty_bank, counterparty_account, merchant_code,
          transaction_status, ledger_status, risk_status, workflow_status, compliance_status,
          classification, pre_screen_result, risk_score, risk_reason_codes,
          sla_deadline, assigned_to, raw_payload, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            row["id"],
            row["txn_ref"],
            _normalize_datetime_value(row["txn_date"]),
            row["value_date"],
            row["amount"],
            row["currency"],
            row["channel"],
            row["direction"],
            row["txn_type"],
            row.get("original_txn_ref"),
            row.get("counterparty_bank"),
            row.get("counterparty_account"),
            row.get("merchant_code"),
            row["transaction_status"],
            row["ledger_status"],
            row["risk_status"],
            row["workflow_status"],
            row["compliance_status"],
            row.get("classification"),
            row.get("pre_screen_result"),
            row.get("risk_score"),
            row.get("risk_reason_codes"),
            _normalize_datetime_value(row.get("sla_deadline")),
            row.get("assigned_to"),
            row.get("raw_payload"),
            _normalize_datetime_value(row["created_at"]),
        ],
    )


def _replace_transaction_values(conn: duckdb.DuckDBPyConnection, transaction_id: str, updates: dict[str, Any]) -> None:
    if not conn.execute("SELECT 1 FROM transactions WHERE id = ?", [transaction_id]).fetchone():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
    if not updates:
        return
    assignments = ", ".join(f"{column} = ?" for column in updates)
    conn.execute(
        f"UPDATE transactions SET {assignments} WHERE id = ?",
        [_normalize_datetime_value(value) for value in updates.values()] + [transaction_id],
    )


def _parse_datetime(value: str | None) -> datetime:
    if not value:
        return datetime.utcnow()
    normalized = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(normalized, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    raise ValueError(f"Invalid txn_date: {value}")


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    return _parse_datetime(value).date()


def _risk_level_from_score(score: float | None) -> str:
    score = score or 0.0
    if score >= RISK_CRITICAL_THRESHOLD:
        return "CRITICAL"
    if score >= RISK_HIGH_THRESHOLD:
        return "HIGH"
    if score >= RISK_MEDIUM_THRESHOLD:
        return "MEDIUM"
    return "LOW"


def _workflow_for_risk_level(level: str) -> tuple[str, str, str, str]:
    if level == "LOW":
        return "COMPLETED", "SCORED", "RESOLVED", "NOT_APPLICABLE"
    if level == "MEDIUM":
        return "ON_HOLD", "UNDER_REVIEW", "IN_WORKLIST", "NOT_APPLICABLE"
    return "ON_HOLD", "UNDER_REVIEW", "CFO_REVIEW", "FLAGGED"


def _row_payload(row: dict[str, str]) -> str:
    payload_keys = [
        "expected_risk_level",
        "source",
        "from_entity",
        "to_entity",
        "payment_format",
        "fan_out_ratio",
        "bank_pair_freq",
        "is_cross_border",
        "scenario",
    ]
    payload: dict[str, Any] = {}
    for key in payload_keys:
        value = row.get(key)
        if value not in (None, ""):
            if key in {"fan_out_ratio", "bank_pair_freq"}:
                try:
                    payload[key] = float(value)
                except ValueError:
                    payload[key] = value
            elif key == "is_cross_border":
                payload[key] = str(value).strip().lower() in {"1", "true", "yes", "y"}
            else:
                payload[key] = value
    return json.dumps(payload, ensure_ascii=False)


def _unique_txn_ref(conn: duckdb.DuckDBPyConnection, txn_ref: str, row_number: int) -> str:
    if not conn.execute("SELECT 1 FROM transactions WHERE txn_ref = ?", [txn_ref]).fetchone():
        return txn_ref

    base = txn_ref[:56]
    suffix_seed = datetime.utcnow().strftime("%H%M%S%f")
    for attempt in range(1, 50):
        candidate = f"{base}-R{suffix_seed}{row_number:04d}{attempt:02d}"
        if not conn.execute("SELECT 1 FROM transactions WHERE txn_ref = ?", [candidate]).fetchone():
            return candidate
    raise ValueError(f"Cannot generate unique txn_ref for duplicate {txn_ref}")


def _transaction_filters(
    *,
    search: str | None = None,
    currency: str | None = None,
    channel: str | None = None,
    direction: str | None = None,
    workflow_status: str | None = None,
    risk_level: str | None = None,
    classification: str | None = None,
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []

    if search:
        clauses.append(
            """
            (LOWER(txn_ref) LIKE LOWER(?)
             OR LOWER(COALESCE(counterparty_bank, '')) LIKE LOWER(?)
             OR LOWER(COALESCE(counterparty_account, '')) LIKE LOWER(?)
             OR LOWER(COALESCE(merchant_code, '')) LIKE LOWER(?))
            """
        )
        needle = f"%{search}%"
        params.extend([needle, needle, needle, needle])

    if currency:
        clauses.append("currency = ?")
        params.append(currency.upper())

    if channel:
        clauses.append("channel = ?")
        params.append(channel.upper())

    if direction:
        clauses.append("direction = ?")
        params.append(direction.upper())

    if workflow_status:
        clauses.append("workflow_status = ?")
        params.append(workflow_status.upper())

    if classification:
        clauses.append("classification = ?")
        params.append(classification.upper())

    if risk_level:
        level = risk_level.upper()
        if level == "CRITICAL":
            clauses.append("risk_score >= ?")
            params.append(RISK_CRITICAL_THRESHOLD)
        elif level == "HIGH":
            clauses.append("risk_score >= ? AND risk_score < ?")
            params.extend([RISK_HIGH_THRESHOLD, RISK_CRITICAL_THRESHOLD])
        elif level == "MEDIUM":
            clauses.append("risk_score >= ? AND risk_score < ?")
            params.extend([RISK_MEDIUM_THRESHOLD, RISK_HIGH_THRESHOLD])
        elif level == "LOW":
            clauses.append("risk_score < ? AND risk_score IS NOT NULL")
            params.append(RISK_MEDIUM_THRESHOLD)
        elif level == "UNSCORED":
            clauses.append("risk_score IS NULL")

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, params


@router.get("/summary")
async def transaction_summary(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    search: str | None = Query(None),
    currency: str | None = Query(None),
    channel: str | None = Query(None),
    direction: str | None = Query(None),
    workflow_status: str | None = Query(None),
    risk_level: str | None = Query(None),
    classification: str | None = Query(None),
) -> dict[str, Any]:
    where, params = _transaction_filters(
        search=search,
        currency=currency,
        channel=channel,
        direction=direction,
        workflow_status=workflow_status,
        risk_level=risk_level,
        classification=classification,
    )
    row = conn.execute(
        f"""
        SELECT
          COUNT(*) AS total,
          COALESCE(SUM(CASE WHEN risk_score >= ? THEN 1 ELSE 0 END), 0) AS critical,
          COALESCE(SUM(CASE WHEN risk_score >= ? AND risk_score < ? THEN 1 ELSE 0 END), 0) AS high,
          COALESCE(SUM(CASE WHEN risk_score >= ? AND risk_score < ? THEN 1 ELSE 0 END), 0) AS medium,
          COALESCE(SUM(CASE WHEN risk_score < ? AND risk_score IS NOT NULL THEN 1 ELSE 0 END), 0) AS low,
          COALESCE(SUM(CASE WHEN risk_score IS NULL THEN 1 ELSE 0 END), 0) AS unscored,
          COALESCE(SUM(CASE WHEN workflow_status = 'CFO_REVIEW' THEN 1 ELSE 0 END), 0) AS cfo_review,
          COALESCE(SUM(CASE WHEN workflow_status = 'ESCALATED' THEN 1 ELSE 0 END), 0) AS escalated,
          COALESCE(SUM(CASE WHEN workflow_status = 'RESOLVED' THEN 1 ELSE 0 END), 0) AS resolved,
          COALESCE(AVG(risk_score), 0) AS avg_score
        FROM transactions
        {where}
        """,
        [
            RISK_CRITICAL_THRESHOLD,
            RISK_HIGH_THRESHOLD,
            RISK_CRITICAL_THRESHOLD,
            RISK_MEDIUM_THRESHOLD,
            RISK_HIGH_THRESHOLD,
            RISK_MEDIUM_THRESHOLD,
            *params,
        ],
    ).fetchone()
    channels = _rows_to_dicts(
        conn.execute(
            f"""
            SELECT channel AS name, COUNT(*) AS count
            FROM transactions
            {where}
            GROUP BY channel
            ORDER BY count DESC
            LIMIT 10
            """,
            params,
        )
    )
    return {
        "total": int(row[0] or 0),
        "risk": {
            "CRITICAL": int(row[1] or 0),
            "HIGH": int(row[2] or 0),
            "MEDIUM": int(row[3] or 0),
            "LOW": int(row[4] or 0),
            "UNSCORED": int(row[5] or 0),
        },
        "workflow": {
            "CFO_REVIEW": int(row[6] or 0),
            "ESCALATED": int(row[7] or 0),
            "RESOLVED": int(row[8] or 0),
        },
        "avg_score": float(row[9] or 0),
        "channels": channels,
    }


@router.get("")
async def list_transactions(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    limit: int = Query(50, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    search: str | None = Query(None),
    currency: str | None = Query(None),
    channel: str | None = Query(None),
    direction: str | None = Query(None),
    workflow_status: str | None = Query(None),
    risk_level: str | None = Query(None),
    classification: str | None = Query(None),
    sort: str = Query("risk"),
) -> dict[str, Any]:
    where, params = _transaction_filters(
        search=search,
        currency=currency,
        channel=channel,
        direction=direction,
        workflow_status=workflow_status,
        risk_level=risk_level,
        classification=classification,
    )

    order_by = "risk_score DESC NULLS LAST, txn_date DESC"
    if sort == "recent":
        order_by = "created_at DESC, txn_date DESC"
    elif sort == "txn_date":
        order_by = "txn_date DESC, created_at DESC"

    total = conn.execute(f"SELECT COUNT(*) FROM transactions {where}", params).fetchone()[0]
    rows = _rows_to_dicts(
        conn.execute(
            f"""
            WITH latest_risk AS (
              SELECT
                rs.transaction_id,
                rs.model_version,
                rs.is_fallback,
                xe.feature_weights,
                xe.explanation_text,
                ROW_NUMBER() OVER (PARTITION BY rs.transaction_id ORDER BY rs.scored_at DESC) AS rn
              FROM risk_scores rs
              LEFT JOIN xai_explanations xe ON xe.risk_score_id = rs.id
            )
            SELECT
              t.id,
              t.txn_ref,
              t.txn_date,
              t.value_date,
              t.amount,
              t.currency,
              t.channel,
              t.direction,
              t.txn_type,
              t.counterparty_bank,
              t.counterparty_account,
              t.merchant_code,
              t.transaction_status,
              t.ledger_status,
              t.risk_status,
              t.workflow_status,
              t.compliance_status,
              t.classification,
              t.risk_score,
              t.risk_reason_codes,
              t.raw_payload,
              t.created_at,
              lr.model_version AS risk_model_version,
              lr.is_fallback AS risk_is_fallback,
              lr.feature_weights AS xai_feature_weights,
              lr.explanation_text AS xai_explanation_text
            FROM transactions t
            LEFT JOIN latest_risk lr ON lr.transaction_id = t.id AND lr.rn = 1
            {where}
            ORDER BY {order_by}
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )
    )

    return {"total": int(total), "limit": limit, "offset": offset, "items": rows}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_transaction(
    payload: TransactionCreate,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
    publisher: Annotated[EventPublisher, Depends(get_event_publisher)],
) -> dict[str, Any]:
    """Create transaction with inline pre-screen + ML risk scoring.

    Flow:
      1. Pre-screen synchronously — BLOCK on critical hits (return 403)
      2. Insert transaction with PENDING_SCORING risk status
      3. Inline ML scoring with 2s SLA — fallback to rule-based on timeout
      4. Return full transaction including risk_assessment
    """
    import asyncio
    data = _normalize_payload(payload.model_dump())
    settings = get_settings()
    transaction_id = conn.execute("SELECT uuid()").fetchone()[0]

    # ── Step 1: Pre-screen (blacklist, velocity, AML typology) ───────────────
    try:
        pre_screen_result = pre_screen(
            conn,
            txn_id=str(transaction_id),
            counterparty_account=data.get("counterparty_account"),
            counterparty_bank=data.get("counterparty_bank"),
            merchant_code=data.get("merchant_code"),
            amount=Decimal(str(data["amount"])),
            currency=data["currency"],
            channel=data["channel"],
            txn_ref=data["txn_ref"],
            performed_by=current_user.get("sub", "system"),
        )
    except Exception as exc:
        # Pre-screen failure shouldn't block transaction — log and continue
        import logging
        logging.getLogger(__name__).warning("Pre-screen failed: %s", exc)
        pre_screen_result = None

    # BLOCK on critical pre-screen hits
    if pre_screen_result and pre_screen_result.recommendation == "BLOCK":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": "Transaction blocked by pre-screen",
                "severity": pre_screen_result.severity,
                "reason_codes": pre_screen_result.reason_codes,
                "blacklist_hits": pre_screen_result.blacklist_hits,
            },
        )

    # Set risk_status based on pre-screen recommendation
    if pre_screen_result and pre_screen_result.recommendation == "REVIEW":
        data["risk_status"] = "PRE_SCREEN_REVIEW"

    # ── Step 2: Insert transaction ──────────────────────────────────────────
    try:
        _insert_transaction_row(
            conn,
            {
                "id": transaction_id,
                "txn_ref": data["txn_ref"],
                "txn_date": data["txn_date"],
                "value_date": data["value_date"],
                "amount": data["amount"],
                "currency": data["currency"],
                "channel": data["channel"],
                "direction": data["direction"],
                "txn_type": data["txn_type"],
                "counterparty_bank": data["counterparty_bank"],
                "counterparty_account": data["counterparty_account"],
                "merchant_code": data["merchant_code"],
                "transaction_status": data["transaction_status"],
                "ledger_status": data["ledger_status"],
                "risk_status": data["risk_status"],
                "workflow_status": data["workflow_status"],
                "compliance_status": data["compliance_status"],
                "risk_score": data["risk_score"],
                "created_at": _utcnow(),
            },
        )
    except duckdb.ConstraintException as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    audit_service.log(
        conn,
        entity_type="transaction",
        entity_id=str(transaction_id),
        action="CREATE",
        performed_by=current_user["sub"],
        field_name="txn_ref",
        new_value=data["txn_ref"],
    )

    # ── Step 3: Inline ML scoring with SLA ──────────────────────────────────
    risk_assessment: dict[str, Any] | None = None
    try:
        scored = await asyncio.wait_for(
            score_transaction(conn, UUID(str(transaction_id)), publisher, settings),
            timeout=2.0,
        )
        level = _risk_level_from_score(scored.score)
        _, _, new_workflow, _ = _workflow_for_risk_level(level)
        risk_assessment = {
            "score": float(scored.score),
            "risk_level": level,
            "reason_codes": list(scored.reason_codes or []),
            "model_version": scored.model_version,
            "is_fallback": scored.is_fallback,
            "workflow_status": new_workflow,
        }
    except asyncio.TimeoutError:
        # Async fallback — keep PENDING_SCORING status, batch job will pick up
        risk_assessment = {"score": None, "risk_level": "PENDING_SCORING",
                           "reason_codes": ["INLINE_TIMEOUT"], "is_fallback": True}
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("Inline scoring failed: %s", exc)
        risk_assessment = {"score": None, "risk_level": "PENDING_SCORING",
                           "reason_codes": ["SCORING_ERROR"], "is_fallback": True}

    txn = _get_transaction(conn, str(transaction_id))
    txn["pre_screen_result"] = {
        "passed": pre_screen_result.passed if pre_screen_result else None,
        "recommendation": pre_screen_result.recommendation if pre_screen_result else None,
        "severity": pre_screen_result.severity if pre_screen_result else None,
        "reason_codes": list(pre_screen_result.reason_codes) if pre_screen_result else [],
    } if pre_screen_result else None
    txn["risk_assessment"] = risk_assessment
    return txn


@router.post(
    "/import-csv",
    response_model=TransactionImportResult,
    status_code=status.HTTP_201_CREATED,
)
async def import_transactions_csv(
    file: Annotated[UploadFile, File(...)],
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    publisher: Annotated[EventPublisher, Depends(get_event_publisher)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> TransactionImportResult:
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Only CSV files are supported")

    raw = await file.read()
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    required = {"txn_ref", "txn_date", "amount", "currency", "channel", "direction"}
    if not reader.fieldnames or not required.issubset({name.strip() for name in reader.fieldnames}):
        missing = ", ".join(sorted(required - set(reader.fieldnames or [])))
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Missing required columns: {missing}")

    settings = get_settings()
    result = TransactionImportResult(file_name=file.filename, imported=0, skipped=0, low_auto_approved=0, medium_finance_review=0, high_cfo_review=0, critical_cfo_review=0)
    pending_scores: list[tuple[UUID, str, str]] = []

    for row_number, row in enumerate(reader, start=2):
        try:
            normalized = {str(k).strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}
            original_txn_ref = normalized["txn_ref"]
            txn_ref = _unique_txn_ref(conn, original_txn_ref, row_number)
            duplicate = conn.execute(
                "SELECT id, risk_score, risk_status FROM transactions WHERE txn_ref = ?",
                [txn_ref],
            ).fetchone()
            recover_existing = bool(duplicate and duplicate[1] is None and duplicate[2] in {"ML_SCORING", "UNSCORED"})
            if duplicate and not recover_existing:
                result.skipped += 1
                result.errors.append(f"Row {row_number}: duplicate txn_ref {txn_ref}")
                continue

            transaction_id = duplicate[0] if recover_existing else conn.execute("SELECT uuid()").fetchone()[0]
            txn_date = _parse_datetime(normalized.get("txn_date"))
            amount = Decimal(str(normalized["amount"]))
            currency = normalized["currency"].upper()
            channel = normalized["channel"].upper()
            direction = normalized["direction"].upper()

            if not recover_existing:
                _insert_transaction_row(
                    conn,
                    {
                        "id": transaction_id,
                        "txn_ref": txn_ref,
                        "txn_date": txn_date,
                        "value_date": _parse_date(normalized.get("value_date")),
                        "amount": amount,
                        "currency": currency,
                        "channel": channel,
                        "direction": direction,
                        "txn_type": (normalized.get("txn_type") or "NORMAL").upper(),
                        "counterparty_bank": normalized.get("counterparty_bank") or None,
                        "counterparty_account": normalized.get("counterparty_account") or None,
                        "merchant_code": normalized.get("merchant_code") or None,
                        "transaction_status": "PRE_SCREENING",
                        "ledger_status": "NONE",
                        "risk_status": "ML_SCORING",
                        "workflow_status": "NONE",
                        "compliance_status": "NOT_APPLICABLE",
                        "classification": normalized.get("classification") or None,
                        "pre_screen_result": None,
                        "risk_score": None,
                        "risk_reason_codes": None,
                        "sla_deadline": None,
                        "assigned_to": None,
                        "raw_payload": _row_payload(normalized),
                        "created_at": _utcnow(),
                    },
                )

            pending_scores.append((UUID(str(transaction_id)), txn_ref, original_txn_ref))
        except Exception as exc:
            result.skipped += 1
            result.errors.append(f"Row {row_number}: {exc}")

    if pending_scores:
        scored_results = await score_transactions_batch(
            conn,
            [transaction_id for transaction_id, _, _ in pending_scores],
            publisher,
            settings,
        )
        for (transaction_id, txn_ref, original_txn_ref), scored in zip(pending_scores, scored_results, strict=True):
            level = _risk_level_from_score(scored.score)
            _, _, new_workflow, _ = _workflow_for_risk_level(level)
            audit_service.log(
                conn,
                entity_type="transaction",
                entity_id=str(transaction_id),
                action="CREATE",
                performed_by=current_user["sub"],
                field_name="import_csv",
                new_value=f"{txn_ref}:{level}:{new_workflow}",
                old_value=original_txn_ref if original_txn_ref != txn_ref else None,
                reason=f"Imported from {file.filename}",
            )
            result.imported += 1
            if len(result.sample_refs) < 10:
                result.sample_refs.append(txn_ref)
            if level == "LOW":
                result.low_auto_approved += 1
            elif level == "MEDIUM":
                result.medium_finance_review += 1
            elif level == "HIGH":
                result.high_cfo_review += 1
            else:
                result.critical_cfo_review += 1

    return result


@router.get("/reviewed")
async def list_reviewed_transactions(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    action: str = Query("ALL", pattern="^(ALL|APPROVE|REJECT)$"),
) -> dict[str, Any]:
    action_filter = action.upper()
    reviewed_cte = """
        WITH latest_review AS (
          SELECT
            entity_id,
            action AS audit_review_action,
            performed_by AS audit_reviewed_by,
            performed_at AS audit_reviewed_at,
            reason AS audit_review_reason,
            ROW_NUMBER() OVER (PARTITION BY entity_id ORDER BY performed_at DESC) AS rn
          FROM audit_trail
          WHERE entity_type = 'transaction' AND action IN ('REVIEW_APPROVE', 'REVIEW_REJECT')
        ),
        reviewed_transactions AS (
          SELECT
            t.id,
            t.txn_ref,
            t.txn_date,
            t.value_date,
            t.amount,
            t.currency,
            t.channel,
            t.direction,
            t.txn_type,
            t.counterparty_bank,
            t.counterparty_account,
            t.merchant_code,
            t.transaction_status,
            t.ledger_status,
            t.risk_status,
            t.workflow_status,
            t.compliance_status,
            t.classification,
            t.risk_score,
            t.risk_reason_codes,
            t.raw_payload,
            t.created_at,
            COALESCE(
              lr.audit_review_action,
              CASE
                WHEN t.workflow_status = 'ESCALATED' THEN 'REVIEW_REJECT'
                WHEN t.transaction_status = 'COMPLETED' AND t.workflow_status = 'RESOLVED' THEN 'REVIEW_APPROVE'
                ELSE NULL
              END
            ) AS review_action,
            lr.audit_reviewed_by AS reviewed_by,
            COALESCE(lr.audit_reviewed_at, t.created_at) AS reviewed_at,
            COALESCE(lr.audit_review_reason, 'Recovered from completed review workflow state') AS review_reason
          FROM transactions t
          LEFT JOIN latest_review lr ON t.id = lr.entity_id AND lr.rn = 1
          WHERE
            lr.rn = 1
            OR (
              t.risk_score >= ?
              AND (
                (t.transaction_status = 'COMPLETED' AND t.workflow_status = 'RESOLVED')
                OR t.workflow_status = 'ESCALATED'
              )
            )
        )
    """
    params: list[Any] = [RISK_MEDIUM_THRESHOLD]
    action_where = ""
    if action_filter != "ALL":
        action_where = "WHERE review_action = ?"
        params.append(f"REVIEW_{action_filter}")

    rows = _rows_to_dicts(
        conn.execute(
            f"""
            {reviewed_cte}
            SELECT
              id, txn_ref, txn_date, value_date, amount, currency, channel, direction, txn_type,
              counterparty_bank, counterparty_account, merchant_code, transaction_status, ledger_status,
              risk_status, workflow_status, compliance_status, classification, risk_score, risk_reason_codes,
              raw_payload, created_at, review_action, reviewed_by, reviewed_at, review_reason
            FROM reviewed_transactions
            {action_where}
            ORDER BY reviewed_at DESC, txn_date DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )
    )
    total = conn.execute(
        f"""
        {reviewed_cte}
        SELECT COUNT(*)
        FROM reviewed_transactions
        {action_where}
        """,
        params,
    ).fetchone()[0]
    return {"total": int(total), "limit": limit, "offset": offset, "items": rows}


@router.patch("/{transaction_id}")
async def update_transaction(
    transaction_id: str,
    payload: TransactionUpdate,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    existing = _get_transaction(conn, transaction_id)
    _ensure_transaction_mutable(existing)
    data = _normalize_payload(payload.model_dump(exclude_unset=True))
    if not data:
        return existing

    updated = {**existing, **data}
    duplicate_ref = conn.execute(
        "SELECT 1 FROM transactions WHERE txn_ref = ? AND id != ?",
        [updated["txn_ref"], transaction_id],
    ).fetchone()
    if duplicate_ref:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Duplicate txn_ref")

    try:
        conn.execute("DELETE FROM transactions WHERE id = ?", [transaction_id])
        _insert_transaction_row(conn, updated)
    except duckdb.ConstraintException as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    for field, new_value in data.items():
        audit_service.log(
            conn,
            entity_type="transaction",
            entity_id=transaction_id,
            action="UPDATE",
            performed_by=current_user["sub"],
            field_name=field,
            old_value=existing.get(field),
            new_value=new_value,
        )
    return _get_transaction(conn, transaction_id)


@router.delete("/{transaction_id}")
async def delete_transaction(
    transaction_id: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, bool]:
    existing = _get_transaction(conn, transaction_id)
    _ensure_transaction_mutable(existing)
    conn.execute("DELETE FROM transactions WHERE id = ?", [transaction_id])
    audit_service.log(
        conn,
        entity_type="transaction",
        entity_id=transaction_id,
        action="DELETE",
        performed_by=current_user["sub"],
        field_name="txn_ref",
        old_value=existing["txn_ref"],
        reason="Manual transaction deletion before financial completion",
    )
    return {"deleted": True}


# ─── Review endpoint ──────────────────────────────────────────────────────────

class ReviewRequest(BaseModel):
    action: str  # "APPROVE" | "REJECT"
    notes: str | None = None


@router.post("/{transaction_id}/review")
async def review_transaction(
    transaction_id: str,
    payload: ReviewRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    """
    Workflow review endpoint.

    CHIEF_ACCOUNTANT reviewing MEDIUM:
      APPROVE → workflow_status=RESOLVED, transaction_status=COMPLETED
      REJECT  → workflow_status=CFO_REVIEW (escalate to CFO)

    CFO reviewing HIGH or escalated MEDIUM (CFO_REVIEW):
      APPROVE → workflow_status=RESOLVED, transaction_status=COMPLETED
      REJECT  → workflow_status=ESCALATED, compliance_status=FLAGGED
    """
    action = payload.action.upper()
    if action not in {"APPROVE", "REJECT"}:
        raise HTTPException(status_code=400, detail="action must be APPROVE or REJECT")

    existing = _get_transaction(conn, transaction_id)
    role = current_user.get("role", "").upper()
    risk_score = existing.get("risk_score") or 0.0

    def risk_level(score: float) -> str:
        return _risk_level_from_score(score)

    level = risk_level(risk_score)
    wf = existing.get("workflow_status", "")
    txn_status = existing.get("transaction_status", "")
    if txn_status in {"COMPLETED", "CLOSED"} or wf in {"RESOLVED", "ESCALATED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Transaction has already reached a terminal review state",
        )

    # Permission check
    if role in ("CHIEF_ACCOUNTANT", "ADMIN") and level == "MEDIUM" and wf in {"IN_WORKLIST", "UNDER_REVIEW"}:
        reviewer = "CHIEF_ACCOUNTANT"
    elif role in ("CFO", "ADMIN") and (wf == "CFO_REVIEW" or (level in {"HIGH", "CRITICAL"} and wf in {"CFO_REVIEW", "UNDER_REVIEW"})):
        reviewer = "CFO"
    else:
        raise HTTPException(
            status_code=403,
            detail=f"Role '{role}' cannot review a {level} transaction in state '{wf}'"
        )

    # Determine new statuses
    if action == "APPROVE":
        new_workflow = "RESOLVED"
        new_txn_status = "COMPLETED"
        new_risk_status = "SCORED"
        new_compliance = existing.get("compliance_status", "NOT_APPLICABLE")
    else:  # REJECT
        if reviewer == "CHIEF_ACCOUNTANT":
            new_workflow = "CFO_REVIEW"
            new_txn_status = existing["transaction_status"]
            new_risk_status = "UNDER_REVIEW"
            new_compliance = existing.get("compliance_status", "NOT_APPLICABLE")
        else:  # CFO rejects
            new_workflow = "ESCALATED"
            new_txn_status = existing["transaction_status"]
            new_risk_status = "UNDER_REVIEW"
            new_compliance = "FLAGGED"

    updated = {
        **existing,
        "workflow_status": new_workflow,
        "transaction_status": new_txn_status,
        "risk_status": new_risk_status,
        "compliance_status": new_compliance,
    }

    conn.execute("DELETE FROM transactions WHERE id = ?", [transaction_id])
    try:
        _insert_transaction_row(conn, updated)
    except duckdb.ConstraintException as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    audit_service.log(
        conn,
        entity_type="transaction",
        entity_id=transaction_id,
        action=f"REVIEW_{action}",
        performed_by=current_user["sub"],
        field_name="workflow_status",
        old_value=wf,
        new_value=new_workflow,
        reason=payload.notes or f"{reviewer} {action.lower()}d via review endpoint",
    )

    return _get_transaction(conn, transaction_id)
