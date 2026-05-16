"""ML lifecycle management — Model registry, thresholds (SSOT), feedback loop.

Implements Phase 3 of AI plan:
- C1: Model registry với states CANDIDATE → SHADOW → CANARY → PRODUCTION → RETIRED
- C3: Feedback loop từ analyst review để retrain
- C4: Risk thresholds single source of truth (DB-backed)
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID, uuid4

import duckdb
from fastapi import HTTPException, status

from app.services import audit_service


# ── RISK THRESHOLDS (SSOT) ────────────────────────────────────────────────────

def get_threshold(
    conn: duckdb.DuckDBPyConnection,
    name: str,
    *,
    default: float | None = None,
) -> float:
    """Get risk threshold by name (MEDIUM/HIGH/CRITICAL/LOW)."""
    row = conn.execute(
        "SELECT threshold FROM risk_thresholds WHERE name = ?",
        [name.upper()],
    ).fetchone()
    if row is None:
        if default is not None:
            return default
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Threshold {name} không có trong risk_thresholds",
        )
    return float(row[0])


def list_thresholds(conn: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = conn.execute(
        "SELECT name, threshold, description, updated_by, updated_at "
        "FROM risk_thresholds ORDER BY threshold"
    ).fetchall()
    return [
        {
            "name": r[0], "threshold": float(r[1]), "description": r[2],
            "updated_by": r[3], "updated_at": r[4],
        }
        for r in rows
    ]


def update_threshold(
    conn: duckdb.DuckDBPyConnection,
    *,
    name: str,
    threshold: float,
    updated_by: str,
) -> dict:
    name = name.upper()
    if not 0.0 <= threshold <= 1.0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Threshold phải trong khoảng [0.0, 1.0]",
        )
    existing = conn.execute(
        "SELECT threshold FROM risk_thresholds WHERE name = ?", [name]
    ).fetchone()
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Threshold {name} không tồn tại",
        )
    old_value = float(existing[0])
    conn.execute(
        """UPDATE risk_thresholds
           SET threshold = ?, updated_by = ?, updated_at = ?
           WHERE name = ?""",
        [threshold, updated_by, datetime.now(timezone.utc), name],
    )
    audit_service.log(
        conn, entity_type="risk_threshold", entity_id=name,
        action="UPDATE", performed_by=updated_by,
        field_name="threshold",
        old_value=str(old_value), new_value=str(threshold),
        reason=f"Threshold {name} updated",
    )
    return {"name": name, "threshold": threshold, "previous": old_value}


# ── MODEL REGISTRY ────────────────────────────────────────────────────────────

VALID_STATUSES = {"CANDIDATE", "SHADOW", "CANARY", "PRODUCTION", "RETIRED"}


def list_models(
    conn: duckdb.DuckDBPyConnection,
    *,
    status_filter: Optional[str] = None,
) -> list[dict]:
    clauses = []
    params: list[Any] = []
    if status_filter:
        clauses.append("status = ?")
        params.append(status_filter.upper())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT version, model_dir, status, canary_traffic_pct,
               auc, f1, promoted_by, promoted_at, retired_at, notes, created_at
        FROM ml_model_registry {where}
        ORDER BY created_at DESC
        """,
        params,
    ).fetchall()
    return [
        {
            "version": r[0], "model_dir": r[1], "status": r[2],
            "canary_traffic_pct": r[3], "auc": float(r[4]) if r[4] else None,
            "f1": float(r[5]) if r[5] else None,
            "promoted_by": r[6], "promoted_at": r[7], "retired_at": r[8],
            "notes": r[9], "created_at": r[10],
        }
        for r in rows
    ]


def register_model(
    conn: duckdb.DuckDBPyConnection,
    *,
    version: str,
    model_dir: str,
    auc: float | None = None,
    f1: float | None = None,
    notes: str | None = None,
    registered_by: str,
) -> dict:
    """Register a new CANDIDATE model. Use promote_*() to advance lifecycle."""
    existing = conn.execute(
        "SELECT 1 FROM ml_model_registry WHERE version = ?", [version]
    ).fetchone()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Model version {version} đã tồn tại",
        )
    conn.execute(
        """INSERT INTO ml_model_registry
           (version, model_dir, status, canary_traffic_pct, auc, f1, notes, created_at)
           VALUES (?, ?, 'CANDIDATE', 0, ?, ?, ?, ?)""",
        [version, model_dir, auc, f1, notes, datetime.now(timezone.utc)],
    )
    audit_service.log(
        conn, entity_type="ml_model", entity_id=version,
        action="CREATE", performed_by=registered_by,
        new_value=f"{model_dir}:CANDIDATE",
        reason=f"Model {version} registered as CANDIDATE",
    )
    return _get_model(conn, version)


def promote_to_shadow(
    conn: duckdb.DuckDBPyConnection,
    version: str,
    *,
    promoted_by: str,
) -> dict:
    """SHADOW: model receives all traffic but its score is NOT returned to caller —
    only logged for offline comparison vs production."""
    return _transition_status(conn, version, "SHADOW", promoted_by,
                                 canary_pct=0)


def promote_to_canary(
    conn: duckdb.DuckDBPyConnection,
    version: str,
    *,
    traffic_pct: int = 5,
    promoted_by: str,
) -> dict:
    """CANARY: model receives traffic_pct% of real traffic (hash-based routing)."""
    if not 1 <= traffic_pct <= 50:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Canary traffic phải trong [1, 50]%",
        )
    return _transition_status(conn, version, "CANARY", promoted_by,
                                 canary_pct=traffic_pct)


def promote_to_production(
    conn: duckdb.DuckDBPyConnection,
    version: str,
    *,
    promoted_by: str,
) -> dict:
    """PRODUCTION: model serves 100% traffic. Previous PRODUCTION → RETIRED."""
    # Retire current production
    conn.execute(
        """UPDATE ml_model_registry
           SET status = 'RETIRED', retired_at = ?
           WHERE status = 'PRODUCTION' AND version != ?""",
        [datetime.now(timezone.utc), version],
    )
    return _transition_status(conn, version, "PRODUCTION", promoted_by,
                                 canary_pct=100)


def rollback_to(
    conn: duckdb.DuckDBPyConnection,
    version: str,
    *,
    performed_by: str,
    reason: str,
) -> dict:
    """Emergency rollback: re-promote a RETIRED version to PRODUCTION."""
    model = _get_model(conn, version)
    if model["status"] not in ("RETIRED", "PRODUCTION", "CANARY"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot rollback to {model['status']} model",
        )
    # Retire current production
    conn.execute(
        """UPDATE ml_model_registry
           SET status = 'RETIRED', retired_at = ?
           WHERE status = 'PRODUCTION' AND version != ?""",
        [datetime.now(timezone.utc), version],
    )
    conn.execute(
        """UPDATE ml_model_registry
           SET status = 'PRODUCTION', canary_traffic_pct = 100,
               retired_at = NULL, promoted_by = ?, promoted_at = ?,
               notes = COALESCE(notes, '') || ' | Rolled back: ' || ?
           WHERE version = ?""",
        [performed_by, datetime.now(timezone.utc), reason, version],
    )
    audit_service.log(
        conn, entity_type="ml_model", entity_id=version,
        action="ROLLBACK", performed_by=performed_by, reason=reason,
    )
    return _get_model(conn, version)


def get_production_model(conn: duckdb.DuckDBPyConnection) -> dict | None:
    """Get the current PRODUCTION model."""
    row = conn.execute(
        """SELECT version, model_dir, status, canary_traffic_pct
           FROM ml_model_registry WHERE status = 'PRODUCTION'
           ORDER BY promoted_at DESC LIMIT 1"""
    ).fetchone()
    if not row:
        return None
    return {"version": row[0], "model_dir": row[1],
            "status": row[2], "canary_traffic_pct": row[3]}


def get_canary_model(conn: duckdb.DuckDBPyConnection) -> dict | None:
    row = conn.execute(
        """SELECT version, model_dir, status, canary_traffic_pct
           FROM ml_model_registry WHERE status = 'CANARY'
           ORDER BY promoted_at DESC LIMIT 1"""
    ).fetchone()
    if not row:
        return None
    return {"version": row[0], "model_dir": row[1],
            "status": row[2], "canary_traffic_pct": row[3]}


def route_to_canary(txn_id: UUID | str, canary_pct: int) -> bool:
    """Decide whether a transaction goes to canary based on hash."""
    if canary_pct <= 0:
        return False
    if canary_pct >= 100:
        return True
    h = hashlib.md5(str(txn_id).encode()).hexdigest()
    bucket = int(h[:8], 16) % 100  # 0-99
    return bucket < canary_pct


def _transition_status(
    conn: duckdb.DuckDBPyConnection,
    version: str,
    new_status: str,
    promoted_by: str,
    *,
    canary_pct: int = 0,
) -> dict:
    if new_status not in VALID_STATUSES:
        raise HTTPException(422, f"Invalid status: {new_status}")
    model = _get_model(conn, version)
    old_status = model["status"]
    conn.execute(
        """UPDATE ml_model_registry
           SET status = ?, canary_traffic_pct = ?,
               promoted_by = ?, promoted_at = ?
           WHERE version = ?""",
        [new_status, canary_pct, promoted_by,
         datetime.now(timezone.utc), version],
    )
    audit_service.log(
        conn, entity_type="ml_model", entity_id=version,
        action="UPDATE", performed_by=promoted_by,
        field_name="status",
        old_value=old_status, new_value=new_status,
        reason=f"{old_status} → {new_status}",
    )
    return _get_model(conn, version)


def _get_model(conn: duckdb.DuckDBPyConnection, version: str) -> dict:
    row = conn.execute(
        """SELECT version, model_dir, status, canary_traffic_pct,
                  auc, f1, promoted_by, promoted_at, retired_at, notes, created_at
           FROM ml_model_registry WHERE version = ?""",
        [version],
    ).fetchone()
    if not row:
        raise HTTPException(404, f"Model {version} không tồn tại")
    return {
        "version": row[0], "model_dir": row[1], "status": row[2],
        "canary_traffic_pct": row[3],
        "auc": float(row[4]) if row[4] else None,
        "f1": float(row[5]) if row[5] else None,
        "promoted_by": row[6], "promoted_at": row[7], "retired_at": row[8],
        "notes": row[9], "created_at": row[10],
    }


# ── FEEDBACK LOOP (C3) ────────────────────────────────────────────────────────

VALID_DECISIONS = {"TRUE_POSITIVE", "FALSE_POSITIVE",
                    "TRUE_NEGATIVE", "FALSE_NEGATIVE"}


def submit_review_feedback(
    conn: duckdb.DuckDBPyConnection,
    *,
    transaction_id: UUID | str,
    analyst_decision: str,
    reviewer: str,
    notes: str | None = None,
) -> dict:
    """Submit analyst feedback for a previously-scored transaction.

    analyst_decision must be one of:
    - TRUE_POSITIVE:  Model said HIGH risk, was actually fraud (correct)
    - FALSE_POSITIVE: Model said HIGH risk, was actually safe (precision loss)
    - TRUE_NEGATIVE:  Model said LOW risk, was actually safe (correct)
    - FALSE_NEGATIVE: Model said LOW risk, was actually fraud (recall loss — worst)
    """
    decision = analyst_decision.upper()
    if decision not in VALID_DECISIONS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"analyst_decision phải là 1 trong {sorted(VALID_DECISIONS)}",
        )

    # Get original risk_score
    score_row = conn.execute(
        """SELECT id, score, risk_level FROM risk_scores
           WHERE transaction_id = ?
           ORDER BY scored_at DESC LIMIT 1""",
        [str(transaction_id)],
    ).fetchone()
    risk_score_id = score_row[0] if score_row else None
    original_score = float(score_row[1]) if score_row else None
    original_risk_level = score_row[2] if score_row else None

    feedback_id = uuid4()
    conn.execute(
        """INSERT INTO review_feedback
           (id, transaction_id, risk_score_id, original_score, original_risk_level,
            analyst_decision, reviewer, reviewed_at, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [str(feedback_id), str(transaction_id),
         str(risk_score_id) if risk_score_id else None,
         original_score, original_risk_level,
         decision, reviewer, datetime.now(timezone.utc), notes],
    )
    audit_service.log(
        conn, entity_type="review_feedback", entity_id=feedback_id,
        action="CREATE", performed_by=reviewer,
        field_name="analyst_decision", new_value=decision,
        reason=f"Feedback on txn {transaction_id}: {decision}",
    )
    return {
        "id": str(feedback_id),
        "transaction_id": str(transaction_id),
        "analyst_decision": decision,
        "original_score": original_score,
        "original_risk_level": original_risk_level,
        "reviewer": reviewer,
    }


def get_feedback_metrics(
    conn: duckdb.DuckDBPyConnection,
    *,
    days: int = 30,
) -> dict:
    """Compute precision/recall/FPR from analyst feedback over last `days`."""
    from datetime import timedelta
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    rows = conn.execute(
        """SELECT analyst_decision, COUNT(*) FROM review_feedback
           WHERE reviewed_at >= ?
           GROUP BY analyst_decision""",
        [cutoff],
    ).fetchall()
    counts = {d: 0 for d in VALID_DECISIONS}
    for decision, count in rows:
        counts[decision] = count

    tp = counts["TRUE_POSITIVE"]
    fp = counts["FALSE_POSITIVE"]
    tn = counts["TRUE_NEGATIVE"]
    fn = counts["FALSE_NEGATIVE"]
    total = tp + fp + tn + fn

    precision = tp / (tp + fp) if (tp + fp) > 0 else None
    recall = tp / (tp + fn) if (tp + fn) > 0 else None
    fpr = fp / (fp + tn) if (fp + tn) > 0 else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision and recall) else None
    )
    return {
        "days": days,
        "total_reviews": total,
        "counts": counts,
        "precision": precision,
        "recall": recall,
        "false_positive_rate": fpr,
        "f1": f1,
    }


def list_feedback(
    conn: duckdb.DuckDBPyConnection,
    *,
    decision_filter: Optional[str] = None,
    limit: int = 100,
) -> list[dict]:
    clauses = []
    params: list[Any] = []
    if decision_filter:
        clauses.append("analyst_decision = ?")
        params.append(decision_filter.upper())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    rows = conn.execute(
        f"""SELECT id, transaction_id, risk_score_id, original_score,
                   original_risk_level, analyst_decision, reviewer,
                   reviewed_at, notes
           FROM review_feedback {where}
           ORDER BY reviewed_at DESC LIMIT ?""",
        params,
    ).fetchall()
    return [
        {
            "id": str(r[0]), "transaction_id": str(r[1]),
            "risk_score_id": str(r[2]) if r[2] else None,
            "original_score": float(r[3]) if r[3] is not None else None,
            "original_risk_level": r[4],
            "analyst_decision": r[5], "reviewer": r[6],
            "reviewed_at": r[7], "notes": r[8],
        }
        for r in rows
    ]
