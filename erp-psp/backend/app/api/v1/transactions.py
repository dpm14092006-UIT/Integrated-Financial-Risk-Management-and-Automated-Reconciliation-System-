from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.core.dependencies import get_db
from app.core.rbac import Role, require_role


router = APIRouter(
    prefix="/transactions",
    tags=["transactions"],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)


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
            row["txn_date"],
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
            row.get("sla_deadline"),
            row.get("assigned_to"),
            row.get("raw_payload"),
            row["created_at"],
        ],
    )


@router.get("")
async def list_transactions(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    limit: int = Query(50, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    search: str | None = Query(None),
    currency: str | None = Query(None),
    channel: str | None = Query(None),
    direction: str | None = Query(None),
) -> dict[str, Any]:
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

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    total = conn.execute(f"SELECT COUNT(*) FROM transactions {where}", params).fetchone()[0]
    rows = _rows_to_dicts(
        conn.execute(
            f"""
            SELECT
              id,
              txn_ref,
              txn_date,
              value_date,
              amount,
              currency,
              channel,
              direction,
              txn_type,
              counterparty_bank,
              counterparty_account,
              merchant_code,
              transaction_status,
              ledger_status,
              risk_status,
              risk_score,
              created_at
            FROM transactions
            {where}
            ORDER BY txn_date DESC, txn_ref DESC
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
) -> dict[str, Any]:
    data = _normalize_payload(payload.model_dump())
    transaction_id = conn.execute("SELECT uuid()").fetchone()[0]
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
                "created_at": conn.execute("SELECT CURRENT_TIMESTAMP").fetchone()[0],
            },
        )
    except duckdb.ConstraintException as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return _get_transaction(conn, str(transaction_id))


@router.patch("/{transaction_id}")
async def update_transaction(
    transaction_id: str,
    payload: TransactionUpdate,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
) -> dict[str, Any]:
    existing = _get_transaction(conn, transaction_id)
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
    return _get_transaction(conn, transaction_id)


@router.delete("/{transaction_id}")
async def delete_transaction(
    transaction_id: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
) -> dict[str, bool]:
    _get_transaction(conn, transaction_id)
    conn.execute("DELETE FROM transactions WHERE id = ?", [transaction_id])
    return {"deleted": True}
