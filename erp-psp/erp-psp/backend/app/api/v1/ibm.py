from __future__ import annotations

from typing import Annotated, Any

import duckdb
from fastapi import APIRouter, Depends, Query

from app.core.dependencies import get_db
from app.core.rbac import Role, require_role


router = APIRouter(
    prefix="/ibm",
    tags=["ibm"],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)


def _rows_to_dicts(cursor: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


@router.get("/summary")
async def summary(conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)]) -> dict[str, Any]:
    metadata = conn.execute(
        """
        SELECT dataset, accounts_count, transactions_count, laundering_count,
               operational_transactions, reconciliation_rows, imported_at
        FROM ibm_import_metadata
        WHERE dataset = 'HI-Small'
        """
    ).fetchone()
    if not metadata:
        return {
            "dataset": "HI-Small",
            "loaded": False,
            "accounts_count": 0,
            "transactions_count": 0,
            "laundering_count": 0,
            "operational_transactions": 0,
            "reconciliation_rows": 0,
            "banks_count": 0,
            "entities_count": 0,
            "total_amount_paid": 0,
            "total_amount_received": 0,
            "top_banks": [],
            "risk_buckets": [],
        }

    totals = conn.execute(
        """
        SELECT
            COUNT(DISTINCT from_bank) AS banks_count,
            COUNT(DISTINCT COALESCE(from_entity_id, '')) AS entities_count,
            SUM(amount_paid) AS total_amount_paid,
            SUM(amount_received) AS total_amount_received
        FROM ibm_small_combined
        """
    ).fetchone()
    top_banks = _rows_to_dicts(
        conn.execute(
            """
            SELECT COALESCE(from_bank_name, 'Unknown') AS bank_name,
                   COUNT(*) AS txn_count,
                   SUM(amount_paid) AS amount_paid,
                   SUM(is_laundering) AS laundering_count
            FROM ibm_small_combined
            GROUP BY 1
            ORDER BY txn_count DESC
            LIMIT 8
            """
        )
    )
    risk_buckets = _rows_to_dicts(
        conn.execute(
            """
            SELECT
                CASE
                    WHEN risk_score >= 0.85 THEN 'CRITICAL'
                    WHEN risk_score >= 0.60 THEN 'HIGH'
                    WHEN risk_score >= 0.30 THEN 'MEDIUM'
                    ELSE 'LOW'
                END AS risk_level,
                COUNT(*) AS txn_count
            FROM transactions
            WHERE txn_ref LIKE 'IBM-SM-%'
            GROUP BY 1
            ORDER BY
                CASE risk_level
                    WHEN 'CRITICAL' THEN 1
                    WHEN 'HIGH' THEN 2
                    WHEN 'MEDIUM' THEN 3
                    ELSE 4
                END
            """
        )
    )
    return {
        "dataset": metadata[0],
        "loaded": True,
        "accounts_count": int(metadata[1] or 0),
        "transactions_count": int(metadata[2] or 0),
        "laundering_count": int(metadata[3] or 0),
        "operational_transactions": int(metadata[4] or 0),
        "reconciliation_rows": int(metadata[5] or 0),
        "imported_at": metadata[6],
        "banks_count": int(totals[0] or 0),
        "entities_count": int(totals[1] or 0),
        "total_amount_paid": float(totals[2] or 0),
        "total_amount_received": float(totals[3] or 0),
        "top_banks": top_banks,
        "risk_buckets": risk_buckets,
    }


@router.get("/accounts")
async def accounts(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    search: str | None = Query(None),
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if search:
        clauses.append(
            "(LOWER(bank_name) LIKE LOWER(?) OR LOWER(account_number) LIKE LOWER(?) OR LOWER(entity_name) LIKE LOWER(?))"
        )
        needle = f"%{search}%"
        params.extend([needle, needle, needle])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    total = conn.execute(f"SELECT COUNT(*) FROM ibm_small_accounts {where}", params).fetchone()[0]
    rows = _rows_to_dicts(
        conn.execute(
            f"""
            SELECT bank_name, bank_id, account_number, entity_id, entity_name
            FROM ibm_small_accounts
            {where}
            ORDER BY bank_name, account_number
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )
    )
    return {"total": int(total), "limit": limit, "offset": offset, "items": rows}


@router.get("/transactions")
async def transactions(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    search: str | None = Query(None),
    laundering: bool | None = Query(None),
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if search:
        clauses.append(
            """
            (LOWER(txn_ref) LIKE LOWER(?)
             OR LOWER(from_account) LIKE LOWER(?)
             OR LOWER(to_account) LIKE LOWER(?)
             OR LOWER(COALESCE(from_entity_name, '')) LIKE LOWER(?)
             OR LOWER(COALESCE(to_entity_name, '')) LIKE LOWER(?))
            """
        )
        needle = f"%{search}%"
        params.extend([needle, needle, needle, needle, needle])
    if laundering is not None:
        clauses.append("is_laundering = ?")
        params.append(1 if laundering else 0)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    total = conn.execute(f"SELECT COUNT(*) FROM ibm_small_combined {where}", params).fetchone()[0]
    rows = _rows_to_dicts(
        conn.execute(
            f"""
            SELECT txn_ref, txn_timestamp, from_bank_name, from_account, from_entity_name,
                   to_bank_name, to_account, to_entity_name,
                   amount_paid, payment_currency, amount_received, receiving_currency,
                   payment_format, channel, currency_code, is_laundering
            FROM ibm_small_combined
            {where}
            ORDER BY txn_timestamp DESC, txn_ref DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )
    )
    return {"total": int(total), "limit": limit, "offset": offset, "items": rows}
