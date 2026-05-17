from __future__ import annotations

import io
import json
import logging
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID, uuid4

import duckdb
import polars as pl
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.dependencies import get_db, get_event_publisher
from app.core.events import TransactionImportEvent
from app.core.event_publisher import EventPublisher
from app.core.rbac import Role, get_current_user, require_role
from app.services import audit_service
from app.services import governance_service
from app.services.ledger_service import create_reversing_entry
from app.services.pre_screening_service import screen as pre_screen
from app.services.risk_service import (
    RISK_CRITICAL_THRESHOLD,
    RISK_HIGH_THRESHOLD,
    RISK_MEDIUM_THRESHOLD,
    score_transaction,
    score_transactions_batch,
)


router = APIRouter(
    prefix="/transactions",
    tags=["transactions"],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)

logger = logging.getLogger(__name__)
IMPORT_SCORE_CHUNK_SIZE = 100

TERMINAL_TRANSACTION_STATUSES = {"COMPLETED", "CANCELLED", "REVERSED", "VOIDED"}
CONTROLLED_TRANSACTION_FIELDS = {
    "transaction_status",
    "ledger_status",
    "risk_status",
    "workflow_status",
    "compliance_status",
}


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
    import_batch_id: str | None = None
    parquet_path: str | None = None
    parquet_rows: int = 0
    imported: int
    skipped: int
    low_auto_approved: int
    medium_finance_review: int
    high_cfo_review: int
    critical_cfo_review: int
    errors: list[str] = Field(default_factory=list)
    sample_refs: list[str] = Field(default_factory=list)


class TransactionImportJobResponse(BaseModel):
    job_id: str
    status: str
    phase: str
    file_name: str
    import_batch_id: str
    parquet_rows: int
    imported: int = 0
    skipped: int = 0
    progress: float = 0.0
    message: str | None = None
    result: TransactionImportResult | None = None


class TransactionTimelineEvent(BaseModel):
    event_type: str
    old_status: str | None = None
    new_status: str | None = None
    performed_by: str
    reason: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class TransactionReverseRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def _normalize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    for key in ("currency", "channel", "direction", "txn_type", "transaction_status", "ledger_status", "risk_status", "workflow_status", "compliance_status"):
        if payload.get(key) is not None:
            payload[key] = str(payload[key]).upper()
    return payload


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _record_transaction_event(
    conn: duckdb.DuckDBPyConnection,
    *,
    transaction_id: str,
    event_type: str,
    performed_by: str,
    old_status: str | None = None,
    new_status: str | None = None,
    reason: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO transaction_events (
          id, transaction_id, event_type, old_status, new_status,
          performed_by, reason, metadata, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            conn.execute("SELECT uuid()").fetchone()[0],
            transaction_id,
            event_type,
            old_status,
            new_status,
            performed_by,
            reason,
            _json_dumps(metadata or {}),
            _utcnow(),
        ],
    )


def _normalize_txn_status(status: str | None) -> str:
    normalized = (status or "RECEIVED").upper()
    mapping = {
        "VALIDATING": "RECEIVED",
        "VALIDATION_FAILED": "CANCELLED",
        "PRE_SCREENING": "ON_HOLD",
        "BLOCKED": "ON_HOLD",
        "PROCESSING": "RECEIVED",
        "FAILED": "CANCELLED",
        "CLOSED": "COMPLETED",
        "VOID": "VOIDED",
    }
    return mapping.get(normalized, normalized)


def _safe_stem(filename: str) -> str:
    stem = Path(filename).stem or "transactions"
    return "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in stem)[:80]


def _stage_csv_import_as_parquet(raw: bytes, filename: str, batch_id: str) -> tuple[pl.DataFrame, Path]:
    text = raw.decode("utf-8-sig")
    try:
        frame = pl.read_csv(
            io.StringIO(text),
            infer_schema_length=0,
            null_values=[""],
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid CSV file: {exc}",
        ) from exc

    if not frame.columns:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="CSV file is empty")

    renamed = {column: column.strip() for column in frame.columns if column != column.strip()}
    if renamed:
        frame = frame.rename(renamed)

    required = {"txn_ref", "txn_date", "amount", "currency", "channel", "direction"}
    present = set(frame.columns)
    if not required.issubset(present):
        missing = ", ".join(sorted(required - present))
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Missing required columns: {missing}")

    import_dir = Path("data") / "transactions" / "imports"
    import_dir.mkdir(parents=True, exist_ok=True)
    staged_at = datetime.utcnow().strftime("%Y%m%d%H%M%S")
    parquet_path = import_dir / f"{staged_at}_{batch_id}_{_safe_stem(filename)}.parquet"
    frame.write_parquet(parquet_path, compression="zstd")
    return frame, parquet_path


def _normalize_import_row(row: dict[str, Any]) -> dict[str, str]:
    return {
        str(key).strip(): ("" if value is None else str(value).strip())
        for key, value in row.items()
        if key is not None
    }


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
    if transaction.get("immutable_after_signoff"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Signed-off financial transactions are immutable; create a correction, reversal, or amendment record instead",
        )
    if transaction["ledger_status"] in {"POSTED", "REVERSED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Posted financial transactions are immutable; create a reversal or adjustment instead",
        )
    if _normalize_txn_status(transaction["transaction_status"]) in TERMINAL_TRANSACTION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Completed financial transactions are locked; create a reversal or adjustment instead",
        )


def _insert_transaction_row(conn: duckdb.DuckDBPyConnection, row: dict[str, Any]) -> None:
    transaction_status = _normalize_txn_status(row["transaction_status"])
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
            transaction_status,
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


_ALLOWED_UPDATE_COLUMNS = {
    "txn_ref", "txn_date", "value_date", "amount", "currency", "channel", "direction",
    "txn_type", "original_txn_ref", "counterparty_bank", "counterparty_account",
    "merchant_code", "transaction_status", "ledger_status", "risk_status",
    "workflow_status", "compliance_status", "classification", "pre_screen_result",
    "risk_score", "risk_reason_codes", "sla_deadline", "assigned_to", "raw_payload",
}


def _replace_transaction_values(conn: duckdb.DuckDBPyConnection, transaction_id: str, updates: dict[str, Any]) -> None:
    if not conn.execute("SELECT 1 FROM transactions WHERE id = ?", [transaction_id]).fetchone():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
    if not updates:
        return
    bad_columns = set(updates) - _ALLOWED_UPDATE_COLUMNS
    if bad_columns:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid columns: {', '.join(sorted(bad_columns))}")
    assignments = ", ".join(f"{column} = ?" for column in updates)
    conn.execute(
        f"UPDATE transactions SET {assignments} WHERE id = ?",
        [_normalize_datetime_value(value) for value in updates.values()] + [transaction_id],
    )


def _latest_transaction_event(
    conn: duckdb.DuckDBPyConnection,
    transaction_id: str,
    event_types: tuple[str, ...] | None = None,
) -> dict[str, Any] | None:
    where = "WHERE transaction_id = ?"
    params: list[Any] = [transaction_id]
    if event_types:
        placeholders = ", ".join("?" for _ in event_types)
        where += f" AND event_type IN ({placeholders})"
        params.extend(event_types)
    rows = _rows_to_dicts(
        conn.execute(
            f"""
            SELECT event_type, old_status, new_status, performed_by, reason, metadata, created_at
            FROM transaction_events
            {where}
            ORDER BY created_at DESC
            LIMIT 1
            """,
            params,
        )
    )
    return rows[0] if rows else None


def _linked_journal_entry_id(conn: duckdb.DuckDBPyConnection, transaction_id: str) -> str | None:
    row = conn.execute(
        """
        SELECT CAST(je.id AS VARCHAR)
        FROM journal_entries je
        JOIN journal_lines jl ON jl.entry_id = je.id
        WHERE jl.source_document_type = 'transaction'
          AND CAST(jl.source_document_id AS VARCHAR) = ?
        ORDER BY je.created_at DESC
        LIMIT 1
        """,
        [transaction_id],
    ).fetchone()
    return row[0] if row else None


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


def _risk_level_from_score(
    score: float | None,
    conn: duckdb.DuckDBPyConnection | None = None,
) -> str:
    score = score or 0.0
    if conn is not None:
        level, _ = governance_service.score_to_risk_level(conn, score)
        return level
    if score >= governance_service._DEFAULT_POLICY["high_max"]:
        return "CRITICAL"
    if score >= governance_service._DEFAULT_POLICY["medium_max"]:
        return "HIGH"
    if score >= governance_service._DEFAULT_POLICY["low_max"]:
        return "MEDIUM"
    return "LOW"


def _workflow_for_risk_level(level: str) -> tuple[str, str, str, str]:
    if level == "LOW":
        return "COMPLETED", "SCORED", "RESOLVED", "NOT_APPLICABLE"
    if level == "MEDIUM":
        return "ON_HOLD", "UNDER_REVIEW", "IN_WORKLIST", "NOT_APPLICABLE"
    if level == "CRITICAL":
        return "ON_HOLD", "UNDER_REVIEW", "COMPLIANCE_REVIEW", "FLAGGED"
    return "ON_HOLD", "UNDER_REVIEW", "CFO_REVIEW", "FLAGGED"


def _row_payload(row: dict[str, str]) -> str:
    payload_keys = [
        "expected_risk_level",
        "source",
        "import_batch_id",
        "import_file",
        "parquet_path",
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


def _import_result_from_job_row(row: dict[str, Any]) -> TransactionImportResult:
    return TransactionImportResult(
        file_name=row["file_name"],
        import_batch_id=row["import_batch_id"],
        parquet_path=row["parquet_path"],
        parquet_rows=int(row["parquet_rows"] or 0),
        imported=int(row["imported"] or 0),
        skipped=int(row["skipped"] or 0),
        low_auto_approved=int(row["low_auto_approved"] or 0),
        medium_finance_review=int(row["medium_finance_review"] or 0),
        high_cfo_review=int(row["high_cfo_review"] or 0),
        critical_cfo_review=int(row["critical_cfo_review"] or 0),
        errors=json.loads(row["errors"] or "[]"),
        sample_refs=json.loads(row["sample_refs"] or "[]"),
    )


def _job_response_from_row(row: dict[str, Any]) -> TransactionImportJobResponse:
    total = int(row["parquet_rows"] or 0)
    done = int(row["imported"] or 0) + int(row["skipped"] or 0)
    progress = 1.0 if row["status"] == "COMPLETED" else (done / total if total else 0.0)
    return TransactionImportJobResponse(
        job_id=str(row["id"]),
        status=row["status"],
        phase=row["phase"],
        file_name=row["file_name"],
        import_batch_id=row["import_batch_id"],
        parquet_rows=total,
        imported=int(row["imported"] or 0),
        skipped=int(row["skipped"] or 0),
        progress=round(min(max(progress, 0.0), 1.0), 4),
        message=row.get("message"),
        result=_import_result_from_job_row(row) if row["status"] == "COMPLETED" else None,
    )


def _get_import_job(conn: duckdb.DuckDBPyConnection, job_id: str) -> dict[str, Any]:
    rows = _rows_to_dicts(
        conn.execute(
            """
            SELECT
              id, file_name, import_batch_id, parquet_path, parquet_rows, status, phase,
              imported, skipped, low_auto_approved, medium_finance_review,
              high_cfo_review, critical_cfo_review, errors, sample_refs, message,
              created_by, created_at, started_at, completed_at, updated_at
            FROM transaction_import_jobs
            WHERE id = ?
            """,
            [job_id],
        )
    )
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import job not found")
    return rows[0]


def _update_import_job(conn: duckdb.DuckDBPyConnection, job_id: str, **updates: Any) -> None:
    if not updates:
        return
    row = _get_import_job(conn, job_id)
    row.update(updates)
    row["updated_at"] = _utcnow()
    values = [
        row["id"],
        row["file_name"],
        row["import_batch_id"],
        row["parquet_path"],
        row["parquet_rows"],
        row["status"],
        row["phase"],
        row["imported"],
        row["skipped"],
        row["low_auto_approved"],
        row["medium_finance_review"],
        row["high_cfo_review"],
        row["critical_cfo_review"],
        row["errors"],
        row["sample_refs"],
        row.get("message"),
        row["created_by"],
        row["created_at"],
        row.get("started_at"),
        row.get("completed_at"),
        row["updated_at"],
    ]
    conn.execute("DELETE FROM transaction_import_jobs WHERE id = ?", [job_id])
    conn.execute(
        """
        INSERT INTO transaction_import_jobs (
          id, file_name, import_batch_id, parquet_path, parquet_rows, status, phase,
          imported, skipped, low_auto_approved, medium_finance_review,
          high_cfo_review, critical_cfo_review, errors, sample_refs, message,
          created_by, created_at, started_at, completed_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [_normalize_datetime_value(value) for value in values],
    )


def _create_import_job(
    conn: duckdb.DuckDBPyConnection,
    *,
    file_name: str,
    import_batch_id: str,
    parquet_path: str,
    parquet_rows: int,
    created_by: str,
) -> str:
    now = _utcnow()
    job_id = conn.execute("SELECT uuid()").fetchone()[0]
    conn.execute(
        """
        INSERT INTO transaction_import_jobs (
          id, file_name, import_batch_id, parquet_path, parquet_rows,
          status, phase, created_by, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, 'QUEUED', 'queued', ?, ?, ?)
        """,
        [job_id, file_name, import_batch_id, parquet_path, parquet_rows, created_by, now, now],
    )
    return str(job_id)


async def _publish_import_event(
    publisher: EventPublisher,
    *,
    job_id: str | None,
    file_name: str,
    import_batch_id: str,
    result: TransactionImportResult,
    status_value: str,
    phase: str,
) -> None:
    if not job_id:
        return
    await publisher.publish(
        TransactionImportEvent(
            job_id=job_id,
            import_batch_id=import_batch_id,
            file_name=file_name,
            status=status_value,
            phase=phase,
            parquet_rows=result.parquet_rows,
            imported=result.imported,
            skipped=result.skipped,
            high_cfo_review=result.high_cfo_review,
            critical_compliance_review=result.critical_cfo_review,
        )
    )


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
def transaction_summary(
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
          COALESCE(SUM(CASE WHEN workflow_status = 'COMPLIANCE_REVIEW' THEN 1 ELSE 0 END), 0) AS compliance_review,
          COALESCE(SUM(CASE WHEN workflow_status = 'IN_WORKLIST' THEN 1 ELSE 0 END), 0) AS in_worklist,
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
            "COMPLIANCE_REVIEW": int(row[7] or 0),
            "IN_WORKLIST": int(row[8] or 0),
            "ESCALATED": int(row[9] or 0),
            "RESOLVED": int(row[10] or 0),
        },
        "avg_score": float(row[11] or 0),
        "channels": channels,
    }


@router.get("")
def list_transactions(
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
            WITH filtered_txns AS (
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
                t.created_at
              FROM transactions t
              {where}
            ),
            page_txns AS (
              SELECT *
              FROM filtered_txns
              ORDER BY {order_by}
              LIMIT ? OFFSET ?
            ),
            latest_risk AS (
              SELECT
                rs.transaction_id,
                rs.model_version,
                rs.is_fallback,
                xe.feature_weights,
                xe.explanation_text,
                ROW_NUMBER() OVER (PARTITION BY rs.transaction_id ORDER BY rs.scored_at DESC) AS rn
              FROM risk_scores rs
              JOIN page_txns pt ON pt.id = rs.transaction_id
              LEFT JOIN xai_explanations xe ON xe.risk_score_id = rs.id
            )
            SELECT
              pt.id,
              pt.txn_ref,
              pt.txn_date,
              pt.value_date,
              pt.amount,
              pt.currency,
              pt.channel,
              pt.direction,
              pt.txn_type,
              pt.counterparty_bank,
              pt.counterparty_account,
              pt.merchant_code,
              pt.transaction_status,
              pt.ledger_status,
              pt.risk_status,
              pt.workflow_status,
              pt.compliance_status,
              pt.classification,
              pt.risk_score,
              pt.risk_reason_codes,
              pt.raw_payload,
              pt.created_at,
              lr.model_version AS risk_model_version,
              lr.is_fallback AS risk_is_fallback,
              lr.feature_weights AS xai_feature_weights,
              lr.explanation_text AS xai_explanation_text
            FROM page_txns pt
            LEFT JOIN latest_risk lr ON lr.transaction_id = pt.id AND lr.rn = 1
            ORDER BY {order_by}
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
        data["risk_status"] = "PRE_SCREENING"
        data["transaction_status"] = "ON_HOLD"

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
    except duckdb.ConstraintException:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Data conflict: a uniqueness or integrity constraint was violated")

    audit_service.log(
        conn,
        entity_type="transaction",
        entity_id=str(transaction_id),
        action="CREATE",
        performed_by=current_user["sub"],
        field_name="txn_ref",
        new_value=data["txn_ref"],
    )
    _record_transaction_event(
        conn,
        transaction_id=str(transaction_id),
        event_type="CREATE",
        performed_by=current_user["sub"],
        new_status=_normalize_txn_status(data["transaction_status"]),
        metadata={"txn_ref": data["txn_ref"], "source": "manual_create"},
    )

    # ── Step 3: Inline ML scoring with SLA ──────────────────────────────────
    risk_assessment: dict[str, Any] | None = None
    try:
        scored = await asyncio.wait_for(
            score_transaction(conn, UUID(str(transaction_id)), publisher, settings),
            timeout=2.0,
        )
        level = _risk_level_from_score(scored.score, conn)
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


async def _process_transaction_import_frame(
    *,
    conn: duckdb.DuckDBPyConnection,
    file_name: str,
    import_batch_id: str,
    parquet_path: Path,
    frame: pl.DataFrame,
    publisher: EventPublisher,
    settings: Any,
    performed_by: str,
    job_id: str | None = None,
) -> TransactionImportResult:
    result = TransactionImportResult(
        file_name=file_name,
        import_batch_id=import_batch_id,
        parquet_path=str(parquet_path),
        parquet_rows=frame.height,
        imported=0,
        skipped=0,
        low_auto_approved=0,
        medium_finance_review=0,
        high_cfo_review=0,
        critical_cfo_review=0,
    )
    pending_scores: list[tuple[UUID, str, str]] = []

    if job_id:
        _update_import_job(conn, job_id, status="RUNNING", phase="importing", started_at=_utcnow(), message="Importing CSV rows")

    for row_number, row in enumerate(frame.iter_rows(named=True), start=2):
        try:
            normalized = _normalize_import_row(row)
            normalized["source"] = normalized.get("source") or "transaction_import_csv"
            normalized["import_batch_id"] = import_batch_id
            normalized["import_file"] = file_name
            normalized["parquet_path"] = str(parquet_path)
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
                        "transaction_status": "RECEIVED",
                        "ledger_status": "NONE",
                        "risk_status": "ML_SCORING",
                        "workflow_status": "NONE",
                        "compliance_status": "NOT_APPLICABLE",
                        "classification": (normalized.get("classification") or "TEST_IMPORT").upper(),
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
        if job_id:
            _update_import_job(conn, job_id, phase="scoring", message="Scoring transactions with AI engine")

        for offset in range(0, len(pending_scores), IMPORT_SCORE_CHUNK_SIZE):
            chunk = pending_scores[offset : offset + IMPORT_SCORE_CHUNK_SIZE]
            scored_results = await score_transactions_batch(
                conn,
                [transaction_id for transaction_id, _, _ in chunk],
                publisher,
                settings,
            )
            for (transaction_id, txn_ref, original_txn_ref), scored in zip(chunk, scored_results, strict=True):
                level = _risk_level_from_score(scored.score, conn)
                _, _, new_workflow, _ = _workflow_for_risk_level(level)
                audit_service.log(
                    conn,
                    entity_type="transaction",
                    entity_id=str(transaction_id),
                    action="CREATE",
                    performed_by=performed_by,
                    field_name="import_csv",
                    new_value=f"{txn_ref}:{level}:{new_workflow}",
                    old_value=original_txn_ref if original_txn_ref != txn_ref else None,
                    reason=f"Imported from {file_name}",
                )
                _record_transaction_event(
                    conn,
                    transaction_id=str(transaction_id),
                    event_type="CREATE",
                    performed_by=performed_by,
                    new_status=_get_transaction(conn, str(transaction_id))["transaction_status"],
                    reason=f"Imported from {file_name}",
                    metadata={
                        "txn_ref": txn_ref,
                        "import_batch_id": import_batch_id,
                        "parquet_path": str(parquet_path),
                    },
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

            if job_id:
                _update_import_job(
                    conn,
                    job_id,
                    imported=result.imported,
                    skipped=result.skipped,
                    low_auto_approved=result.low_auto_approved,
                    medium_finance_review=result.medium_finance_review,
                    high_cfo_review=result.high_cfo_review,
                    critical_cfo_review=result.critical_cfo_review,
                    errors=json.dumps(result.errors, ensure_ascii=False),
                    sample_refs=json.dumps(result.sample_refs, ensure_ascii=False),
                    message=f"Scored {result.imported}/{len(pending_scores)} transactions",
                )
                await _publish_import_event(
                    publisher,
                    job_id=job_id,
                    file_name=file_name,
                    import_batch_id=import_batch_id,
                    result=result,
                    status_value="RUNNING",
                    phase="scoring",
                )

    return result


async def _run_transaction_import_job(
    *,
    database_path: str,
    redis_url: str,
    bentoml_url: str,
    job_id: str,
    file_name: str,
    import_batch_id: str,
    parquet_path: str,
    performed_by: str,
) -> None:
    conn = duckdb.connect(database_path)
    publisher = EventPublisher(redis_url)
    try:
        frame = pl.read_parquet(parquet_path)
        settings = get_settings()
        settings.bentoml_url = bentoml_url
        result = await _process_transaction_import_frame(
            conn=conn,
            file_name=file_name,
            import_batch_id=import_batch_id,
            parquet_path=Path(parquet_path),
            frame=frame,
            publisher=publisher,
            settings=settings,
            performed_by=performed_by,
            job_id=job_id,
        )
        _update_import_job(
            conn,
            job_id,
            status="COMPLETED",
            phase="completed",
            imported=result.imported,
            skipped=result.skipped,
            low_auto_approved=result.low_auto_approved,
            medium_finance_review=result.medium_finance_review,
            high_cfo_review=result.high_cfo_review,
            critical_cfo_review=result.critical_cfo_review,
            errors=json.dumps(result.errors, ensure_ascii=False),
            sample_refs=json.dumps(result.sample_refs, ensure_ascii=False),
            message="Import completed",
            completed_at=_utcnow(),
        )
        await _publish_import_event(
            publisher,
            job_id=job_id,
            file_name=file_name,
            import_batch_id=import_batch_id,
            result=result,
            status_value="COMPLETED",
            phase="completed",
        )
    except Exception as exc:
        logger.exception("Transaction import job %s failed", job_id)
        _update_import_job(
            conn,
            job_id,
            status="FAILED",
            phase="failed",
            message=str(exc),
            completed_at=_utcnow(),
        )
    finally:
        await publisher.close()
        conn.close()


@router.post(
    "/import-csv",
    response_model=TransactionImportJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def import_transactions_csv(
    file: Annotated[UploadFile, File(...)],
    background_tasks: BackgroundTasks,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> TransactionImportJobResponse:
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Only CSV files are supported")

    raw = await file.read()
    import_batch_id = uuid4().hex[:12].upper()
    frame, parquet_path = _stage_csv_import_as_parquet(raw, file.filename, import_batch_id)
    settings = get_settings()
    performed_by = current_user.get("sub") or current_user.get("email") or "system"
    job_id = _create_import_job(
        conn,
        file_name=file.filename,
        import_batch_id=import_batch_id,
        parquet_path=str(parquet_path),
        parquet_rows=frame.height,
        created_by=performed_by,
    )
    background_tasks.add_task(
        _run_transaction_import_job,
        database_path=settings.database_path,
        redis_url=settings.redis_url,
        bentoml_url=settings.bentoml_url,
        job_id=job_id,
        file_name=file.filename,
        import_batch_id=import_batch_id,
        parquet_path=str(parquet_path),
        performed_by=performed_by,
    )
    return _job_response_from_row(_get_import_job(conn, job_id))


@router.get("/imports/{job_id}", response_model=TransactionImportJobResponse)
async def get_transaction_import_job(
    job_id: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
) -> TransactionImportJobResponse:
    return _job_response_from_row(_get_import_job(conn, job_id))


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
            transaction_id,
            event_type AS review_event_type,
            performed_by AS reviewed_by,
            created_at AS reviewed_at,
            reason AS review_reason,
            ROW_NUMBER() OVER (PARTITION BY transaction_id ORDER BY created_at DESC) AS rn
          FROM transaction_events
          WHERE event_type IN ('REVIEW_APPROVE', 'REVIEW_REJECT')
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
              lr.review_event_type,
              CASE
                WHEN t.workflow_status = 'ESCALATED' THEN 'REVIEW_REJECT'
                WHEN t.transaction_status = 'COMPLETED' AND t.workflow_status = 'RESOLVED' THEN 'REVIEW_APPROVE'
                ELSE NULL
              END
            ) AS review_action,
            lr.reviewed_by,
            COALESCE(lr.reviewed_at, t.created_at) AS reviewed_at,
            COALESCE(lr.review_reason, 'Recovered from completed review workflow state') AS review_reason
          FROM transactions t
          LEFT JOIN latest_review lr ON CAST(t.id AS VARCHAR) = CAST(lr.transaction_id AS VARCHAR) AND lr.rn = 1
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


@router.get("/{transaction_id}/timeline", response_model=list[TransactionTimelineEvent])
async def get_transaction_timeline(
    transaction_id: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
) -> list[TransactionTimelineEvent]:
    _get_transaction(conn, transaction_id)
    rows = _rows_to_dicts(
        conn.execute(
            """
            SELECT event_type, old_status, new_status, performed_by, reason, metadata, created_at
            FROM transaction_events
            WHERE transaction_id = ?
            ORDER BY created_at DESC
            """,
            [transaction_id],
        )
    )
    return [
        TransactionTimelineEvent(
            event_type=row["event_type"],
            old_status=row.get("old_status"),
            new_status=row.get("new_status"),
            performed_by=row["performed_by"],
            reason=row.get("reason"),
            metadata=json.loads(row.get("metadata") or "{}"),
            created_at=row["created_at"],
        )
        for row in rows
    ]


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
    forbidden = sorted(CONTROLLED_TRANSACTION_FIELDS.intersection(data))
    if forbidden:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Lifecycle fields are immutable via PATCH: {', '.join(forbidden)}",
        )

    updated = {**existing, **data}
    duplicate_ref = conn.execute(
        "SELECT 1 FROM transactions WHERE txn_ref = ? AND id != ?",
        [updated["txn_ref"], transaction_id],
    ).fetchone()
    if duplicate_ref:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Duplicate txn_ref")

    try:
        _replace_transaction_values(conn, transaction_id, data)
    except duckdb.ConstraintException:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Data conflict: a uniqueness or integrity constraint was violated")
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
    _record_transaction_event(
        conn,
        transaction_id=transaction_id,
        event_type="UPDATE",
        performed_by=current_user["sub"],
        old_status=_normalize_txn_status(existing["transaction_status"]),
        new_status=_normalize_txn_status(existing["transaction_status"]),
        metadata={"changed_fields": data},
    )
    return _get_transaction(conn, transaction_id)


@router.delete("/{transaction_id}")
async def delete_transaction(
    transaction_id: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
    reason: str = Query(..., min_length=3),
) -> dict[str, bool]:
    existing = _get_transaction(conn, transaction_id)
    _ensure_transaction_mutable(existing)
    old_status = _normalize_txn_status(existing["transaction_status"])
    _replace_transaction_values(
        conn,
        transaction_id,
        {
            "transaction_status": "VOIDED",
            "workflow_status": "RESOLVED",
        },
    )
    audit_service.log(
        conn,
        entity_type="transaction",
        entity_id=transaction_id,
        action="UPDATE",
        performed_by=current_user["sub"],
        field_name="transaction_status",
        old_value=old_status,
        new_value="VOIDED",
        reason=reason,
    )
    _record_transaction_event(
        conn,
        transaction_id=transaction_id,
        event_type="VOID",
        performed_by=current_user["sub"],
        old_status=old_status,
        new_status="VOIDED",
        reason=reason,
        metadata={"txn_ref": existing["txn_ref"]},
    )
    return {"deleted": True}


# ─── Review endpoint ──────────────────────────────────────────────────────────

class ReviewRequest(BaseModel):
    action: str  # "APPROVE" | "REJECT"
    notes: str | None = None


@router.post("/{transaction_id}/reverse")
async def reverse_transaction(
    transaction_id: str,
    payload: TransactionReverseRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    existing = _get_transaction(conn, transaction_id)
    current_status = _normalize_txn_status(existing["transaction_status"])
    if current_status in {"REVERSED", "VOIDED", "CANCELLED"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Transaction is already cancelled or reversed")

    reversal_ref = _unique_txn_ref(conn, f"REV-{existing['txn_ref']}", 1)
    reversal_id = conn.execute("SELECT uuid()").fetchone()[0]
    reversal_metadata: dict[str, Any] = {"reversal_of": existing["txn_ref"]}
    linked_journal_entry_id = _linked_journal_entry_id(conn, transaction_id)
    if linked_journal_entry_id:
        reversal_entry = create_reversing_entry(
            conn,
            linked_journal_entry_id,
            created_by=current_user["sub"],
            reason=payload.reason,
        )
        reversal_metadata["reversing_journal_entry_id"] = str(reversal_entry.id)

    original_payload = json.loads(existing.get("raw_payload") or "{}")
    _insert_transaction_row(
        conn,
        {
            **existing,
            "id": reversal_id,
            "txn_ref": reversal_ref,
            "original_txn_ref": existing["txn_ref"],
            "txn_type": "REVERSAL",
            "transaction_status": "REVERSED",
            "ledger_status": "REVERSED" if existing["ledger_status"] == "POSTED" else existing["ledger_status"],
            "risk_status": "REVIEWED",
            "workflow_status": "RESOLVED",
            "raw_payload": _json_dumps({**original_payload, **reversal_metadata}),
            "created_at": _utcnow(),
        },
    )
    _replace_transaction_values(
        conn,
        transaction_id,
        {
            "transaction_status": "REVERSED",
            "workflow_status": "RESOLVED",
            "ledger_status": "REVERSED" if existing["ledger_status"] == "POSTED" else existing["ledger_status"],
        },
    )
    audit_service.log(
        conn,
        entity_type="transaction",
        entity_id=transaction_id,
        action="REVERSE",
        performed_by=current_user["sub"],
        field_name="transaction_status",
        old_value=current_status,
        new_value="REVERSED",
        reason=payload.reason,
    )
    _record_transaction_event(
        conn,
        transaction_id=transaction_id,
        event_type="REVERSE",
        performed_by=current_user["sub"],
        old_status=current_status,
        new_status="REVERSED",
        reason=payload.reason,
        metadata={"reversal_txn_ref": reversal_ref, **reversal_metadata},
    )
    _record_transaction_event(
        conn,
        transaction_id=str(reversal_id),
        event_type="CREATE",
        performed_by=current_user["sub"],
        new_status="REVERSED",
        reason=f"Reversal for {existing['txn_ref']}",
        metadata={"original_txn_ref": existing["txn_ref"], **reversal_metadata},
    )
    return _get_transaction(conn, str(reversal_id))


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

      COMPLIANCE reviewing CRITICAL (COMPLIANCE_REVIEW):
        APPROVE → workflow_status=CFO_REVIEW
        REJECT  → workflow_status=ESCALATED, compliance_status=FLAGGED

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
        return _risk_level_from_score(score, conn)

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
    elif role in ("COMPLIANCE", "ADMIN") and wf == "COMPLIANCE_REVIEW":
        reviewer = "COMPLIANCE"
    elif role in ("CFO", "ADMIN") and level == "CRITICAL" and wf == "COMPLIANCE_REVIEW":
        reviewer = "CFO"
    elif role in ("CFO", "ADMIN") and (wf == "CFO_REVIEW" or (level in {"HIGH", "CRITICAL"} and wf in {"CFO_REVIEW", "UNDER_REVIEW"})):
        reviewer = "CFO"
    else:
        raise HTTPException(
            status_code=403,
            detail=f"Role '{role}' cannot review a {level} transaction in state '{wf}'"
        )

    # Determine new statuses
    if action == "APPROVE":
        if reviewer == "COMPLIANCE":
            new_workflow = "CFO_REVIEW"
            new_txn_status = existing["transaction_status"]
            new_risk_status = "UNDER_REVIEW"
            new_compliance = existing.get("compliance_status", "FLAGGED")
        else:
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
        else:
            new_workflow = "ESCALATED"
            new_txn_status = existing["transaction_status"]
            new_risk_status = "UNDER_REVIEW"
            new_compliance = "FLAGGED"

    try:
        _replace_transaction_values(
            conn,
            transaction_id,
            {
                "workflow_status": new_workflow,
                "transaction_status": new_txn_status,
                "risk_status": new_risk_status,
                "compliance_status": new_compliance,
            },
        )
    except duckdb.ConstraintException:
        raise HTTPException(status_code=409, detail="Data conflict: a uniqueness or integrity constraint was violated")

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
    _record_transaction_event(
        conn,
        transaction_id=transaction_id,
        event_type=f"REVIEW_{action}",
        performed_by=current_user["sub"],
        old_status=wf or _normalize_txn_status(existing["transaction_status"]),
        new_status=new_workflow,
        reason=payload.notes or f"{reviewer} {action.lower()}d via review endpoint",
        metadata={"reviewer": reviewer, "risk_level": level},
    )

    return _get_transaction(conn, transaction_id)
