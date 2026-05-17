"""Suspicious Transaction Report (STR) lifecycle service for SBV compliance."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from typing import Any

import duckdb

from app.services import audit_service

logger = logging.getLogger(__name__)

_TERMINAL_STATUSES = {"SUBMITTED", "ACKNOWLEDGED", "REJECTED"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_str_draft(
    conn: duckdb.DuckDBPyConnection,
    *,
    transaction_id: str,
    risk_score_id: str,
    submitted_by: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    txn = conn.execute(
        "SELECT id, txn_ref, amount, currency, risk_score FROM transactions WHERE id = ?",
        [transaction_id],
    ).fetchone()
    if not txn:
        raise ValueError(f"Transaction {transaction_id} not found")

    existing = conn.execute(
        "SELECT id, status FROM str_reports WHERE transaction_id = ? AND status NOT IN ('REJECTED')",
        [transaction_id],
    ).fetchone()
    if existing:
        raise ValueError(f"STR already exists for transaction {transaction_id} (status={existing[1]})")

    str_id = conn.execute("SELECT uuid()").fetchone()[0]
    report_payload = json.dumps({
        "txn_ref": txn[1],
        "amount": str(txn[2]),
        "currency": txn[3],
        "risk_score": txn[4],
        **(payload or {}),
    }, default=str, ensure_ascii=False)

    conn.execute(
        """
        INSERT INTO str_reports (id, transaction_id, risk_score_id, report_date, submitted_by, status, payload, created_at)
        VALUES (?, ?, ?, ?, ?, 'DRAFT', ?, ?)
        """,
        [str_id, transaction_id, risk_score_id, date.today(), submitted_by, report_payload, _utcnow()],
    )
    conn.execute(
        "UPDATE transactions SET compliance_status = 'STR_DRAFTED' WHERE id = ?",
        [transaction_id],
    )
    audit_service.log(
        conn,
        entity_type="str_report",
        entity_id=str_id,
        action="CREATE",
        performed_by=submitted_by,
        field_name="status",
        new_value="DRAFT",
        reason="STR draft created",
    )
    logger.info("STR draft created: %s for transaction %s", str_id, transaction_id)
    return {"id": str_id, "status": "DRAFT", "transaction_id": transaction_id}


def submit_for_review(
    conn: duckdb.DuckDBPyConnection,
    str_id: str,
    reviewed_by: str,
) -> dict[str, str]:
    row = conn.execute("SELECT status, transaction_id FROM str_reports WHERE id = ?", [str_id]).fetchone()
    if not row:
        raise ValueError(f"STR {str_id} not found")
    if row[0] != "DRAFT":
        raise ValueError(f"STR must be DRAFT to submit for review, got {row[0]}")

    conn.execute("UPDATE str_reports SET status = 'PENDING_REVIEW', reviewed_by = ? WHERE id = ?", [reviewed_by, str_id])
    conn.execute("UPDATE transactions SET compliance_status = 'STR_PENDING_REVIEW' WHERE id = ?", [row[1]])
    audit_service.log(
        conn,
        entity_type="str_report",
        entity_id=str_id,
        action="SUBMIT_REVIEW",
        performed_by=reviewed_by,
        field_name="status",
        old_value="DRAFT",
        new_value="PENDING_REVIEW",
    )
    return {"id": str_id, "status": "PENDING_REVIEW"}


def approve_str(
    conn: duckdb.DuckDBPyConnection,
    str_id: str,
    approved_by: str,
) -> dict[str, str]:
    row = conn.execute("SELECT status, transaction_id, submitted_by FROM str_reports WHERE id = ?", [str_id]).fetchone()
    if not row:
        raise ValueError(f"STR {str_id} not found")
    if row[0] != "PENDING_REVIEW":
        raise ValueError(f"STR must be PENDING_REVIEW to approve, got {row[0]}")
    if approved_by == row[2]:
        raise ValueError("Approver cannot be the same as submitter (maker-checker)")

    conn.execute("UPDATE str_reports SET status = 'APPROVED', approved_by = ? WHERE id = ?", [approved_by, str_id])
    conn.execute("UPDATE transactions SET compliance_status = 'STR_APPROVED' WHERE id = ?", [row[1]])
    audit_service.log(
        conn,
        entity_type="str_report",
        entity_id=str_id,
        action="APPROVE",
        performed_by=approved_by,
        field_name="status",
        old_value="PENDING_REVIEW",
        new_value="APPROVED",
    )
    return {"id": str_id, "status": "APPROVED"}


def mark_submitted(
    conn: duckdb.DuckDBPyConnection,
    str_id: str,
    *,
    submitted_by: str,
) -> dict[str, str]:
    row = conn.execute("SELECT status, transaction_id FROM str_reports WHERE id = ?", [str_id]).fetchone()
    if not row:
        raise ValueError(f"STR {str_id} not found")
    if row[0] != "APPROVED":
        raise ValueError(f"STR must be APPROVED before submission, got {row[0]}")

    conn.execute(
        "UPDATE str_reports SET status = 'SUBMITTED', immutable_after_submission = TRUE WHERE id = ?",
        [str_id],
    )
    conn.execute("UPDATE transactions SET compliance_status = 'STR_SUBMITTED' WHERE id = ?", [row[1]])
    audit_service.log(
        conn,
        entity_type="str_report",
        entity_id=str_id,
        action="SUBMIT",
        performed_by=submitted_by,
        field_name="status",
        old_value="APPROVED",
        new_value="SUBMITTED",
        reason="Submitted to regulator",
    )
    logger.info("STR %s submitted to SBV", str_id)
    return {"id": str_id, "status": "SUBMITTED"}


def acknowledge_str(
    conn: duckdb.DuckDBPyConnection,
    str_id: str,
    *,
    acknowledged_by: str,
) -> dict[str, str]:
    row = conn.execute("SELECT status, transaction_id FROM str_reports WHERE id = ?", [str_id]).fetchone()
    if not row:
        raise ValueError(f"STR {str_id} not found")
    if row[0] != "SUBMITTED":
        raise ValueError(f"STR must be SUBMITTED to acknowledge, got {row[0]}")

    conn.execute("UPDATE str_reports SET status = 'ACKNOWLEDGED' WHERE id = ?", [str_id])
    conn.execute("UPDATE transactions SET compliance_status = 'STR_ACKNOWLEDGED' WHERE id = ?", [row[1]])
    audit_service.log(
        conn,
        entity_type="str_report",
        entity_id=str_id,
        action="ACKNOWLEDGE",
        performed_by=acknowledged_by,
        field_name="status",
        old_value="SUBMITTED",
        new_value="ACKNOWLEDGED",
    )
    return {"id": str_id, "status": "ACKNOWLEDGED"}


def reject_str(
    conn: duckdb.DuckDBPyConnection,
    str_id: str,
    rejected_by: str,
    reason: str,
) -> dict[str, str]:
    row = conn.execute("SELECT status, transaction_id FROM str_reports WHERE id = ?", [str_id]).fetchone()
    if not row:
        raise ValueError(f"STR {str_id} not found")
    if row[0] in _TERMINAL_STATUSES:
        raise ValueError(f"Cannot reject STR in terminal status {row[0]}")

    conn.execute(
        "UPDATE str_reports SET status = 'REJECTED', rejection_reason = ? WHERE id = ?",
        [reason, str_id],
    )
    conn.execute("UPDATE transactions SET compliance_status = 'FLAGGED' WHERE id = ?", [row[1]])
    audit_service.log(
        conn,
        entity_type="str_report",
        entity_id=str_id,
        action="REJECT",
        performed_by=rejected_by,
        field_name="status",
        old_value=row[0],
        new_value="REJECTED",
        reason=reason,
    )
    return {"id": str_id, "status": "REJECTED", "reason": reason}


def list_str_reports(
    conn: duckdb.DuckDBPyConnection,
    status_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    where = ""
    params: list[Any] = []
    if status_filter:
        where = "WHERE s.status = ?"
        params.append(status_filter.upper())

    total = conn.execute(f"SELECT COUNT(*) FROM str_reports s {where}", params).fetchone()[0]
    rows = conn.execute(
        f"""
        SELECT s.id, s.transaction_id, s.risk_score_id, s.report_date, s.submitted_by,
               s.reviewed_by, s.approved_by, s.status, s.rejection_reason, s.created_at,
               t.txn_ref, t.amount, t.currency, t.risk_score
        FROM str_reports s
        LEFT JOIN transactions t ON t.id = s.transaction_id
        {where}
        ORDER BY s.created_at DESC
        LIMIT ? OFFSET ?
        """,
        [*params, limit, offset],
    ).fetchall()

    items = []
    for r in rows:
        items.append({
            "id": r[0], "transaction_id": r[1], "risk_score_id": r[2],
            "report_date": r[3], "submitted_by": r[4], "reviewed_by": r[5],
            "approved_by": r[6], "status": r[7], "rejection_reason": r[8],
            "created_at": r[9], "txn_ref": r[10], "amount": r[11],
            "currency": r[12], "risk_score": r[13],
        })
    return {"total": total, "items": items}
