from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import duckdb
from fastapi import HTTPException, status


@dataclass(frozen=True)
class OpenItemCreate:
    party_type: str
    party_id: str
    source_document_type: str
    source_document_id: UUID
    document_number: str | None
    amount: Decimal
    currency: str
    baseline_date: date
    due_date: date
    payment_term: str = "NET30"
    normal_balance: str = "DEBIT"


def create_open_item(conn: duckdb.DuckDBPyConnection, item: OpenItemCreate) -> UUID:
    existing = conn.execute(
        """
        SELECT id FROM subledger_open_items
        WHERE source_document_type = ? AND source_document_id = ?
        """,
        [item.source_document_type, item.source_document_id],
    ).fetchone()
    if existing:
        return UUID(str(existing[0]))

    item_id = uuid4()
    conn.execute(
        """
        INSERT INTO subledger_open_items (
            id, party_type, party_id, source_document_type, source_document_id,
            document_number, original_amount, open_amount, currency, baseline_date,
            due_date, payment_term, normal_balance, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN')
        """,
        [
            item_id, item.party_type.upper(), item.party_id, item.source_document_type,
            item.source_document_id, item.document_number, item.amount, item.amount,
            item.currency, item.baseline_date, item.due_date, item.payment_term,
            item.normal_balance.upper(),
        ],
    )
    return item_id


def get_open_item_for_source(
    conn: duckdb.DuckDBPyConnection,
    source_document_type: str,
    source_document_id: UUID,
) -> dict:
    row = conn.execute(
        """
        SELECT id, party_type, party_id, original_amount, open_amount, currency,
               due_date, payment_term, status
        FROM subledger_open_items
        WHERE source_document_type = ? AND source_document_id = ?
        """,
        [source_document_type, source_document_id],
    ).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Open item not found")
    return {
        "id": str(row[0]),
        "party_type": row[1],
        "party_id": row[2],
        "original_amount": row[3],
        "open_amount": row[4],
        "currency": row[5],
        "due_date": row[6],
        "payment_term": row[7],
        "status": row[8],
    }


def clear_open_item(
    conn: duckdb.DuckDBPyConnection,
    *,
    open_item_id: UUID,
    amount: Decimal,
    clearing_type: str,
    currency: str,
    created_by: str,
    payment_document_number: str | None = None,
    clearing_date: date | None = None,
) -> dict:
    row = conn.execute(
        """
        SELECT open_amount, status
        FROM subledger_open_items
        WHERE id = ?
        """,
        [open_item_id],
    ).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Open item not found")
    open_amount = Decimal(str(row[0]))
    if row[1] == "CLEARED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Open item is already cleared")
    clear_amount = Decimal(str(amount))
    if clear_amount <= 0 or clear_amount > open_amount:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid clearing amount")

    remaining = open_amount - clear_amount
    normalized_type = clearing_type.upper()
    if normalized_type == "FULL" and remaining != 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="FULL clearing requires full amount")
    new_status = "CLEARED" if remaining == 0 else ("RESIDUAL" if normalized_type == "RESIDUAL" else "PARTIAL")
    clearing_id = uuid4()
    clearing_number = f"CLR-{datetime.now(timezone.utc):%Y%m%d%H%M%S%f}"
    now = datetime.now(timezone.utc)

    conn.execute(
        """
        INSERT INTO clearing_documents (
            id, clearing_number, clearing_date, clearing_type, currency, total_amount, created_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [clearing_id, clearing_number, clearing_date or date.today(), normalized_type, currency, clear_amount, created_by, now],
    )
    conn.execute(
        """
        INSERT INTO clearing_lines (
            id, clearing_document_id, open_item_id, payment_document_number, amount
        ) VALUES (?, ?, ?, ?, ?)
        """,
        [uuid4(), clearing_id, open_item_id, payment_document_number, clear_amount],
    )
    conn.execute(
        """
        UPDATE subledger_open_items
        SET open_amount = ?, status = ?, cleared_at = ?
        WHERE id = ?
        """,
        [remaining, new_status, now if new_status == "CLEARED" else None, open_item_id],
    )
    return {
        "clearing_document_id": str(clearing_id),
        "clearing_number": clearing_number,
        "open_item_id": str(open_item_id),
        "cleared_amount": clear_amount,
        "remaining_amount": remaining,
        "status": new_status,
    }


def list_open_items(
    conn: duckdb.DuckDBPyConnection,
    *,
    party_type: str | None = None,
    party_id: str | None = None,
    status_filter: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict]:
    where = ["1 = 1"]
    params: list = []
    if party_type:
        where.append("party_type = ?")
        params.append(party_type.upper())
    if party_id:
        where.append("party_id = ?")
        params.append(party_id)
    if status_filter:
        where.append("status = ?")
        params.append(status_filter.upper())
    params.extend([limit, offset])
    rows = conn.execute(
        f"""
        SELECT id, party_type, party_id, source_document_type, source_document_id,
               document_number, original_amount, open_amount, currency, due_date,
               payment_term, status
        FROM subledger_open_items
        WHERE {' AND '.join(where)}
        ORDER BY due_date ASC, created_at ASC
        LIMIT ? OFFSET ?
        """,
        params,
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "party_type": r[1],
            "party_id": r[2],
            "source_document_type": r[3],
            "source_document_id": str(r[4]),
            "document_number": r[5],
            "original_amount": r[6],
            "open_amount": r[7],
            "currency": r[8],
            "due_date": r[9],
            "payment_term": r[10],
            "status": r[11],
        }
        for r in rows
    ]


def aging(conn: duckdb.DuckDBPyConnection, *, as_of: date, party_type: str | None = None) -> dict:
    where = "status <> 'CLEARED'"
    params: list = [as_of, as_of, as_of, as_of]
    if party_type:
        where += " AND party_type = ?"
        params.append(party_type.upper())
    rows = conn.execute(
        f"""
        SELECT
            CASE
                WHEN date_diff('day', due_date, CAST(? AS DATE)) <= 30 THEN '0-30'
                WHEN date_diff('day', due_date, CAST(? AS DATE)) BETWEEN 31 AND 60 THEN '31-60'
                WHEN date_diff('day', due_date, CAST(? AS DATE)) BETWEEN 61 AND 90 THEN '61-90'
                ELSE '90+'
            END AS bucket,
            COUNT(*) AS count,
            COALESCE(SUM(open_amount), 0) AS total_amount
        FROM subledger_open_items
        WHERE {where}
        GROUP BY bucket
        """,
        params,
    ).fetchall()
    return {"as_of": as_of, "buckets": [{"label": r[0], "count": r[1], "total_amount": r[2]} for r in rows]}
