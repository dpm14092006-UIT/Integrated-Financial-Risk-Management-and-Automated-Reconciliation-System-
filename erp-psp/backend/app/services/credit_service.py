from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import duckdb
from fastapi import HTTPException, status


def exposure(conn: duckdb.DuckDBPyConnection, party_id: str) -> dict:
    open_ar = conn.execute(
        """
        SELECT COALESCE(SUM(open_amount), 0)
        FROM subledger_open_items
        WHERE party_id = ? AND party_type IN ('CUSTOMER', 'MERCHANT') AND status <> 'CLEARED'
        """,
        [party_id],
    ).fetchone()[0]
    overdue = conn.execute(
        """
        SELECT COALESCE(SUM(open_amount), 0)
        FROM subledger_open_items
        WHERE party_id = ? AND party_type IN ('CUSTOMER', 'MERCHANT')
          AND status <> 'CLEARED' AND due_date < CURRENT_DATE
        """,
        [party_id],
    ).fetchone()[0]
    high_risk = conn.execute(
        """
        SELECT COALESCE(SUM(amount), 0)
        FROM transactions
        WHERE merchant_code = ?
          AND risk_status IN ('HIGH', 'CRITICAL')
          AND workflow_status NOT IN ('RESOLVED', 'CLOSED')
        """,
        [party_id],
    ).fetchone()[0]
    master = conn.execute(
        """
        SELECT credit_limit, credit_blocked, risk_category, credit_control_area
        FROM customer_master
        WHERE customer_id = ?
        """,
        [party_id],
    ).fetchone()
    limit = Decimal(str(master[0])) if master else Decimal("0")
    total = Decimal(str(open_ar or 0)) + Decimal(str(overdue or 0)) + Decimal(str(high_risk or 0))
    return {
        "party_id": party_id,
        "credit_limit": limit,
        "credit_blocked": bool(master[1]) if master else False,
        "risk_category": master[2] if master else None,
        "credit_control_area": master[3] if master else None,
        "open_ar": Decimal(str(open_ar or 0)),
        "overdue": Decimal(str(overdue or 0)),
        "unsettled_high_risk_transactions": Decimal(str(high_risk or 0)),
        "exposure": total,
        "available_credit": limit - total if limit else None,
    }


def block(conn: duckdb.DuckDBPyConnection, *, party_id: str, reviewer: str, reason: str) -> dict:
    return _decision(conn, party_id=party_id, decision="BLOCK", reviewer=reviewer, reason=reason)


def release(conn: duckdb.DuckDBPyConnection, *, party_id: str, reviewer: str, reason: str) -> dict:
    return _decision(conn, party_id=party_id, decision="RELEASE", reviewer=reviewer, reason=reason)


def _decision(conn: duckdb.DuckDBPyConnection, *, party_id: str, decision: str, reviewer: str, reason: str) -> dict:
    existing = conn.execute("SELECT 1 FROM customer_master WHERE customer_id = ?", [party_id]).fetchone()
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer or merchant not found")
    is_blocked = decision == "BLOCK"
    conn.execute("UPDATE customer_master SET credit_blocked = ? WHERE customer_id = ?", [is_blocked, party_id])
    try:
        conn.execute("UPDATE merchant_counterparties SET credit_blocked = ? WHERE merchant_code = ?", [is_blocked, party_id])
    except duckdb.Error:
        pass
    exp = exposure(conn, party_id)
    decision_id = uuid4()
    conn.execute(
        """
        INSERT INTO credit_decisions (
            id, party_type, party_id, decision, reviewer, reason, exposure_amount, created_at
        ) VALUES (?, 'MERCHANT', ?, ?, ?, ?, ?, ?)
        """,
        [decision_id, party_id, decision, reviewer, reason, exp["exposure"], datetime.now(timezone.utc)],
    )
    return {"decision_id": str(decision_id), "decision": decision, **exp}
