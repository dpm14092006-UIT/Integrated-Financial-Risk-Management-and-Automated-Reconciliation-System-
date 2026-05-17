from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import uuid4

import duckdb

from app.services import audit_service

CANONICAL_WORKFLOW = {
    "CREATED": "CREATED",
    "PRE_SCREENING": "PRE_SCREENING",
    "RISK_SCORED": "RISK_SCORED",
    "ON_HOLD": "ON_HOLD",
    "IN_WORKLIST": "IN_WORKLIST",
    "CFO_REVIEW": "CFO_REVIEW",
    "COMPLIANCE_REVIEW": "COMPLIANCE_REVIEW",
    "ESCALATED": "ESCALATED",
    "COMPLETED": "COMPLETED",
    "REJECTED": "REJECTED",
    "RESOLVED": "RESOLVED",
}

EXCEPTION_OWNERS = {
    "PARTIAL_MATCH": ("FINANCE", "CHIEF_ACCOUNTANT"),
    "UNMATCHED_RECON": ("FINANCE", "CHIEF_ACCOUNTANT"),
    "MATERIAL_DISCREPANCY": ("CHIEF_ACCOUNTANT", "CFO"),
    "HIGH_RISK_TRANSACTION": ("CFO", "COMPLIANCE"),
    "BLACKLIST_HIT": ("COMPLIANCE", "CFO"),
    "JOURNAL_IMBALANCE": ("CHIEF_ACCOUNTANT", "CFO"),
    "LOCKED_PERIOD_POSTING": ("CHIEF_ACCOUNTANT", "CFO"),
}

_DEFAULT_POLICY = {
    "version": 1,
    "low_max": 0.85,
    "medium_max": 0.95,
    "high_max": 0.99,
    "medium_sla_hours": 24,
    "high_sla_hours": 8,
    "critical_sla_hours": 2,
    "unmatched_recon_sla_hours": 24,
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_default_risk_policy(conn: duckdb.DuckDBPyConnection) -> None:
    row = conn.execute("SELECT 1 FROM risk_policy_configs WHERE is_active = TRUE LIMIT 1").fetchone()
    if row:
        return
    now = utcnow()
    conn.execute(
        """
        INSERT INTO risk_policy_configs (
            id, version, low_max, medium_max, high_max,
            medium_sla_hours, high_sla_hours, critical_sla_hours,
            unmatched_recon_sla_hours, is_active, updated_by, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, TRUE, 'system', ?)
        """,
        [
            str(uuid4()),
            _DEFAULT_POLICY["version"],
            _DEFAULT_POLICY["low_max"],
            _DEFAULT_POLICY["medium_max"],
            _DEFAULT_POLICY["high_max"],
            _DEFAULT_POLICY["medium_sla_hours"],
            _DEFAULT_POLICY["high_sla_hours"],
            _DEFAULT_POLICY["critical_sla_hours"],
            _DEFAULT_POLICY["unmatched_recon_sla_hours"],
            now,
        ],
    )


def get_active_risk_policy(conn: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    ensure_default_risk_policy(conn)
    row = conn.execute(
        """
        SELECT version, low_max, medium_max, high_max,
               medium_sla_hours, high_sla_hours, critical_sla_hours,
               unmatched_recon_sla_hours, updated_by, updated_at
        FROM risk_policy_configs
        WHERE is_active = TRUE
        ORDER BY version DESC
        LIMIT 1
        """
    ).fetchone()
    return {
        "version": int(row[0]),
        "low_max": float(row[1]),
        "medium_max": float(row[2]),
        "high_max": float(row[3]),
        "medium_sla_hours": int(row[4]),
        "high_sla_hours": int(row[5]),
        "critical_sla_hours": int(row[6]),
        "unmatched_recon_sla_hours": int(row[7]),
        "updated_by": row[8],
        "updated_at": row[9],
    }


def upsert_risk_policy(conn: duckdb.DuckDBPyConnection, *, updated_by: str, **policy: Any) -> dict[str, Any]:
    current = get_active_risk_policy(conn)
    if not (0 < policy["low_max"] < policy["medium_max"] < policy["high_max"] <= 1):
        raise ValueError("Risk thresholds must satisfy 0 < low_max < medium_max < high_max <= 1")
    now = utcnow()
    conn.execute("UPDATE risk_policy_configs SET is_active = FALSE WHERE is_active = TRUE")
    version = current["version"] + 1
    policy_id = str(uuid4())
    conn.execute(
        """
        INSERT INTO risk_policy_configs (
            id, version, low_max, medium_max, high_max,
            medium_sla_hours, high_sla_hours, critical_sla_hours,
            unmatched_recon_sla_hours, is_active, updated_by, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, TRUE, ?, ?)
        """,
        [
            policy_id, version, policy["low_max"], policy["medium_max"], policy["high_max"],
            policy["medium_sla_hours"], policy["high_sla_hours"], policy["critical_sla_hours"],
            policy["unmatched_recon_sla_hours"], updated_by, now,
        ],
    )
    audit_service.log(
        conn,
        entity_type="risk_policy",
        entity_id=policy_id,
        action="UPDATE",
        performed_by=updated_by,
        field_name="thresholds",
        old_value=json.dumps(current, default=str),
        new_value=json.dumps({"version": version, **policy}, default=str),
    )
    return get_active_risk_policy(conn)


def score_to_risk_level(conn: duckdb.DuckDBPyConnection, score: float) -> tuple[str, int]:
    policy = get_active_risk_policy(conn)
    if score >= policy["high_max"]:
        return "CRITICAL", policy["version"]
    if score >= policy["medium_max"]:
        return "HIGH", policy["version"]
    if score >= policy["low_max"]:
        return "MEDIUM", policy["version"]
    return "LOW", policy["version"]


def compute_sla_deadline(conn: duckdb.DuckDBPyConnection, risk_level: str, from_dt: datetime | None = None) -> datetime:
    policy = get_active_risk_policy(conn)
    base = from_dt or utcnow()
    level = risk_level.upper()
    hours = {
        "MEDIUM": policy["medium_sla_hours"],
        "HIGH": policy["high_sla_hours"],
        "CRITICAL": policy["critical_sla_hours"],
    }.get(level, policy["medium_sla_hours"])
    return base + timedelta(hours=hours)


def get_exception_owner(exception_type: str) -> tuple[str, str]:
    return EXCEPTION_OWNERS.get(exception_type, ("FINANCE", "CHIEF_ACCOUNTANT"))


def create_decision_override(
    conn: duckdb.DuckDBPyConnection,
    *,
    entity_type: str,
    entity_id: str,
    override_scope: str,
    action: str,
    requested_by: str,
    request_reason: str,
    related_reason_codes: list[str] | None = None,
) -> dict[str, Any]:
    related_reason_codes = related_reason_codes or []
    requires_second_approval = override_scope == "COMPLIANCE_DECISION" or any(
        code.startswith("BLACKLIST_") or code in {"SANCTIONS_OR_BLACKLIST"} for code in related_reason_codes
    )
    status = "PENDING_SECOND_APPROVAL" if requires_second_approval else "APPROVED"
    override_id = str(uuid4())
    now = utcnow()
    conn.execute(
        """
        INSERT INTO decision_overrides (
            id, entity_type, entity_id, override_scope, action,
            requested_by, request_reason, related_reason_codes,
            requires_second_approval, status, approved_by, approval_reason,
            created_at, approved_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            override_id, entity_type, entity_id, override_scope, action,
            requested_by, request_reason, json.dumps(related_reason_codes),
            requires_second_approval, status,
            requested_by if not requires_second_approval else None,
            request_reason if not requires_second_approval else None,
            now, now if not requires_second_approval else None,
        ],
    )
    audit_service.log(
        conn,
        entity_type="decision_override",
        entity_id=override_id,
        action="CREATE",
        performed_by=requested_by,
        field_name="status",
        new_value=status,
        reason=request_reason,
    )
    return get_override(conn, override_id)


def approve_decision_override(
    conn: duckdb.DuckDBPyConnection,
    override_id: str,
    *,
    approved_by: str,
    approval_reason: str,
) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT status, requested_by FROM decision_overrides WHERE id = ?
        """,
        [override_id],
    ).fetchone()
    if not row:
        raise ValueError(f"Override {override_id} not found")
    if row[0] != "PENDING_SECOND_APPROVAL":
        raise ValueError(f"Override {override_id} is not pending second approval")
    if approved_by == row[1]:
        raise ValueError("Second approver must differ from requester")
    now = utcnow()
    conn.execute(
        """
        UPDATE decision_overrides
        SET status = 'APPROVED', approved_by = ?, approval_reason = ?, approved_at = ?
        WHERE id = ?
        """,
        [approved_by, approval_reason, now, override_id],
    )
    audit_service.log(
        conn,
        entity_type="decision_override",
        entity_id=override_id,
        action="APPROVE",
        performed_by=approved_by,
        field_name="status",
        old_value="PENDING_SECOND_APPROVAL",
        new_value="APPROVED",
        reason=approval_reason,
    )
    return get_override(conn, override_id)


def get_override(conn: duckdb.DuckDBPyConnection, override_id: str) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT id, entity_type, entity_id, override_scope, action, requested_by,
               request_reason, requires_second_approval, status, approved_by,
               approval_reason, created_at, approved_at
        FROM decision_overrides WHERE id = ?
        """,
        [override_id],
    ).fetchone()
    if not row:
        raise ValueError(f"Override {override_id} not found")
    return {
        "id": row[0],
        "entity_type": row[1],
        "entity_id": row[2],
        "override_scope": row[3],
        "action": row[4],
        "requested_by": row[5],
        "request_reason": row[6],
        "requires_second_approval": bool(row[7]),
        "status": row[8],
        "approved_by": row[9],
        "approval_reason": row[10],
        "created_at": row[11],
        "approved_at": row[12],
    }


def sign_report(
    conn: duckdb.DuckDBPyConnection,
    *,
    report_type: str,
    report_ref: str,
    signed_off_by: str,
    reason: str | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    signoff_id = str(uuid4())
    now = utcnow()
    conn.execute(
        """
        INSERT INTO report_signoffs (id, report_type, report_ref, signed_off_by, reason, payload, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [signoff_id, report_type, report_ref, signed_off_by, reason, json.dumps(payload or {}), now],
    )
    audit_service.log(
        conn,
        entity_type="report_signoff",
        entity_id=signoff_id,
        action="APPROVE",
        performed_by=signed_off_by,
        field_name="report_type",
        new_value=f"{report_type}:{report_ref}",
        reason=reason,
    )
    return {
        "id": signoff_id,
        "report_type": report_type,
        "report_ref": report_ref,
        "signed_off_by": signed_off_by,
        "reason": reason,
        "created_at": now,
    }


def has_report_signoff(conn: duckdb.DuckDBPyConnection, *, report_type: str, report_ref: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM report_signoffs WHERE report_type = ? AND report_ref = ? LIMIT 1",
        [report_type, report_ref],
    ).fetchone()
    return row is not None


def create_master_data_approval_request(
    conn: duckdb.DuckDBPyConnection,
    *,
    entity_type: str,
    action: str,
    payload: dict[str, Any],
    requested_by: str,
    reason: str,
) -> dict[str, Any]:
    request_id = str(uuid4())
    now = utcnow()
    conn.execute(
        """
        INSERT INTO master_data_approval_requests (
            id, entity_type, action, payload, status,
            requested_by, approved_by, rejected_by, reason, requested_at, decided_at
        ) VALUES (?, ?, ?, ?, 'PENDING_APPROVAL', ?, NULL, NULL, ?, ?, NULL)
        """,
        [request_id, entity_type, action, json.dumps(payload, default=str), requested_by, reason, now],
    )
    audit_service.log(
        conn,
        entity_type="master_data_approval",
        entity_id=request_id,
        action="CREATE",
        performed_by=requested_by,
        field_name="status",
        new_value="PENDING_APPROVAL",
        reason=reason,
    )
    return get_master_data_approval_request(conn, request_id)


def get_master_data_approval_request(conn: duckdb.DuckDBPyConnection, request_id: str) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT id, entity_type, action, status, requested_by, approved_by, rejected_by,
               reason, requested_at, decided_at
        FROM master_data_approval_requests WHERE id = ?
        """,
        [request_id],
    ).fetchone()
    if not row:
        raise ValueError(f"Master data approval request {request_id} not found")
    return {
        "id": row[0],
        "entity_type": row[1],
        "action": row[2],
        "status": row[3],
        "requested_by": row[4],
        "approved_by": row[5],
        "rejected_by": row[6],
        "reason": row[7],
        "requested_at": row[8],
        "decided_at": row[9],
    }


def list_master_data_approval_requests(
    conn: duckdb.DuckDBPyConnection,
    *,
    entity_type: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if entity_type:
        clauses.append("entity_type = ?")
        params.append(entity_type)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT id, entity_type, action, status, requested_by, approved_by, rejected_by,
               reason, requested_at, decided_at
        FROM master_data_approval_requests
        {where}
        ORDER BY requested_at DESC
        """,
        params,
    ).fetchall()
    return [
        {
            "id": row[0],
            "entity_type": row[1],
            "action": row[2],
            "status": row[3],
            "requested_by": row[4],
            "approved_by": row[5],
            "rejected_by": row[6],
            "reason": row[7],
            "requested_at": row[8],
            "decided_at": row[9],
        }
        for row in rows
    ]


def approve_master_data_request(conn: duckdb.DuckDBPyConnection, request_id: str, *, approved_by: str, reason: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT entity_type, action, payload, status, requested_by FROM master_data_approval_requests WHERE id = ?",
        [request_id],
    ).fetchone()
    if not row:
        raise ValueError(f"Master data approval request {request_id} not found")
    entity_type, action, payload_json, status, requested_by = row
    if status != "PENDING_APPROVAL":
        raise ValueError(f"Request {request_id} is not pending approval")
    if approved_by == requested_by:
        raise ValueError("Approver must differ from requester")
    payload = json.loads(payload_json)
    _apply_master_data_request(conn, entity_type=entity_type, action=action, payload=payload, decided_by=approved_by)
    now = utcnow()
    conn.execute(
        """
        UPDATE master_data_approval_requests
        SET status = 'APPROVED', approved_by = ?, decided_at = ?
        WHERE id = ?
        """,
        [approved_by, now, request_id],
    )
    audit_service.log(
        conn,
        entity_type="master_data_approval",
        entity_id=request_id,
        action="APPROVE",
        performed_by=approved_by,
        field_name="status",
        old_value="PENDING_APPROVAL",
        new_value="APPROVED",
        reason=reason,
    )
    return get_master_data_approval_request(conn, request_id)


def reject_master_data_request(conn: duckdb.DuckDBPyConnection, request_id: str, *, rejected_by: str, reason: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT status FROM master_data_approval_requests WHERE id = ?",
        [request_id],
    ).fetchone()
    if not row:
        raise ValueError(f"Master data approval request {request_id} not found")
    if row[0] != "PENDING_APPROVAL":
        raise ValueError(f"Request {request_id} is not pending approval")
    now = utcnow()
    conn.execute(
        """
        UPDATE master_data_approval_requests
        SET status = 'REJECTED', rejected_by = ?, decided_at = ?
        WHERE id = ?
        """,
        [rejected_by, now, request_id],
    )
    audit_service.log(
        conn,
        entity_type="master_data_approval",
        entity_id=request_id,
        action="REJECT",
        performed_by=rejected_by,
        field_name="status",
        old_value="PENDING_APPROVAL",
        new_value="REJECTED",
        reason=reason,
    )
    return get_master_data_approval_request(conn, request_id)


def _apply_master_data_request(
    conn: duckdb.DuckDBPyConnection,
    *,
    entity_type: str,
    action: str,
    payload: dict[str, Any],
    decided_by: str,
) -> None:
    now = utcnow()
    if entity_type == "BLACKLIST_ENTRY" and action == "CREATE":
        conn.execute(
            """
            INSERT INTO blacklist_entries (
                id, entry_type, value, list_name, reason, severity, is_active, added_by, added_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, TRUE, ?, ?, ?)
            """,
            [
                str(uuid4()), payload["entry_type"], payload["value"], payload["list_name"], payload["reason"],
                payload["severity"], decided_by, now, payload.get("expires_at"),
            ],
        )
        return
    if entity_type == "APPROVAL_THRESHOLD" and action in {"CREATE", "UPDATE"}:
        existing = conn.execute(
            "SELECT id FROM approval_thresholds WHERE entity_type = ? AND currency = ?",
            [payload["entity_type"], payload["currency"]],
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE approval_thresholds
                SET auto_approve_limit = ?, accountant_limit = ?, chief_accountant_limit = ?,
                    cfo_required_above = ?, updated_by = ?, updated_at = ?
                WHERE id = ?
                """,
                [
                    payload["auto_approve_limit"], payload["accountant_limit"], payload["chief_accountant_limit"],
                    payload["cfo_required_above"], decided_by, now, existing[0],
                ],
            )
        else:
            conn.execute(
                """
                INSERT INTO approval_thresholds (
                    id, entity_type, currency, auto_approve_limit, accountant_limit,
                    chief_accountant_limit, cfo_required_above, updated_by, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    str(uuid4()), payload["entity_type"], payload["currency"], payload["auto_approve_limit"],
                    payload["accountant_limit"], payload["chief_accountant_limit"], payload["cfo_required_above"],
                    decided_by, now,
                ],
            )
        return
    if entity_type == "FX_RATE" and action in {"CREATE", "UPDATE"}:
        existing = conn.execute(
            "SELECT id FROM fx_rates WHERE rate_date = ? AND from_currency = ? AND to_currency = ? AND source = ?",
            [payload["rate_date"], payload["from_currency"], payload["to_currency"], payload["source"]],
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE fx_rates SET rate = ?, created_at = ? WHERE id = ?",
                [payload["rate"], now, existing[0]],
            )
        else:
            conn.execute(
                """
                INSERT INTO fx_rates (id, rate_date, from_currency, to_currency, rate, source, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    str(uuid4()), payload["rate_date"], payload["from_currency"], payload["to_currency"],
                    payload["rate"], payload["source"], now,
                ],
            )
        return
    raise ValueError(f"Unsupported master data approval action: {entity_type}/{action}")


def upsert_reconciliation_tolerance(
    conn: duckdb.DuckDBPyConnection,
    *,
    bank_code: str | None,
    channel: str | None,
    currency: str | None,
    tolerance_pct: Decimal,
    date_tolerance_days: int,
    updated_by: str,
) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT id FROM recon_tolerance_config
        WHERE (bank_code IS NOT DISTINCT FROM ?)
          AND (channel IS NOT DISTINCT FROM ?)
          AND (currency IS NOT DISTINCT FROM ?)
        LIMIT 1
        """,
        [bank_code, channel, currency],
    ).fetchone()
    now = utcnow()
    if row:
        conn.execute(
            """
            UPDATE recon_tolerance_config
            SET tolerance_pct = ?, date_tolerance_days = ?, updated_by = ?, updated_at = ?
            WHERE id = ?
            """,
            [tolerance_pct, date_tolerance_days, updated_by, now, row[0]],
        )
        config_id = row[0]
    else:
        config_id = str(uuid4())
        conn.execute(
            """
            INSERT INTO recon_tolerance_config (
                id, bank_code, channel, currency, tolerance_pct, date_tolerance_days, updated_by, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [config_id, bank_code, channel, currency, tolerance_pct, date_tolerance_days, updated_by, now],
        )
    audit_service.log(
        conn,
        entity_type="reconciliation_tolerance",
        entity_id=str(config_id),
        action="UPDATE",
        performed_by=updated_by,
        field_name="tolerance_pct",
        new_value=f"{tolerance_pct}|{date_tolerance_days}",
    )
    return {
        "id": str(config_id),
        "bank_code": bank_code,
        "channel": channel,
        "currency": currency,
        "tolerance_pct": tolerance_pct,
        "date_tolerance_days": date_tolerance_days,
    }


def convert_amount_to_vnd_equivalent(
    conn: duckdb.DuckDBPyConnection,
    *,
    amount: Decimal,
    currency: str,
    as_of: date | None = None,
) -> Decimal:
    from app.services.fx_service import get_fx_rate

    if currency.upper() == "VND":
        return amount
    rate = get_fx_rate(conn, from_currency=currency.upper(), to_currency="VND", as_of=as_of)
    if rate is None:
        raise ValueError(f"Missing FX rate for approval conversion: {currency}/VND")
    return amount * rate


def get_approval_amount_basis(
    entity_type: str,
    amount: Decimal,
    variance_amount: Decimal | None = None,
    *,
    amount_basis: str = "GROSS",
) -> Decimal:
    if entity_type.upper() == "RECONCILIATION_ADJUSTMENT":
        amount_basis = "VARIANCE"
    if amount_basis.upper() == "VARIANCE":
        return abs(variance_amount if variance_amount is not None else amount)
    return abs(amount)


def record_sla_breach(
    conn: duckdb.DuckDBPyConnection,
    *,
    entity_type: str,
    entity_id: str,
    sla_deadline: datetime,
    severity: str,
) -> None:
    exists = conn.execute(
        """
        SELECT 1 FROM sla_breach_log
        WHERE entity_type = ? AND entity_id = ? AND resolved_at IS NULL
        LIMIT 1
        """,
        [entity_type, entity_id],
    ).fetchone()
    if exists:
        return
    conn.execute(
        """
        INSERT INTO sla_breach_log (id, entity_type, entity_id, sla_deadline, severity, breached_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [str(uuid4()), entity_type, entity_id, sla_deadline, severity, utcnow()],
    )


def run_sla_escalation(conn: duckdb.DuckDBPyConnection) -> dict[str, int]:
    now = utcnow()
    processed = {"transactions": 0, "reconciliation_results": 0, "journals": 0}
    overdue_txns = conn.execute(
        """
        SELECT id, risk_score, workflow_status, sla_deadline
        FROM transactions
        WHERE sla_deadline IS NOT NULL
          AND sla_deadline < ?
          AND workflow_status IN ('IN_WORKLIST', 'CFO_REVIEW', 'COMPLIANCE_REVIEW', 'ON_HOLD')
        """,
        [now],
    ).fetchall()
    for txn_id, risk_score, workflow_status, sla_deadline in overdue_txns:
        level = "MEDIUM"
        if float(risk_score or 0) >= get_active_risk_policy(conn)["high_max"]:
            level = "CRITICAL"
        elif float(risk_score or 0) >= get_active_risk_policy(conn)["medium_max"]:
            level = "HIGH"
        record_sla_breach(conn, entity_type="transaction", entity_id=str(txn_id), sla_deadline=sla_deadline, severity=level)
        assigned_to = "COMPLIANCE" if level == "CRITICAL" else ("CFO" if level == "HIGH" else "CHIEF_ACCOUNTANT")
        new_workflow = "COMPLIANCE_REVIEW" if level == "CRITICAL" else ("CFO_REVIEW" if level == "HIGH" else "ESCALATED")
        conn.execute(
            "UPDATE transactions SET assigned_to = ?, workflow_status = ? WHERE id = ?",
            [assigned_to, new_workflow, str(txn_id)],
        )
        processed["transactions"] += 1

    overdue_recon = conn.execute(
        """
        SELECT rr.id, mq.sla_deadline
        FROM reconciliation_results rr
        JOIN reconciliation_manual_queue mq ON mq.result_id = rr.id
        WHERE rr.match_type IN ('UNMATCHED', 'PENDING_MANUAL')
          AND mq.sla_deadline < ?
        """,
        [now],
    ).fetchall()
    for result_id, sla_deadline in overdue_recon:
        record_sla_breach(
            conn,
            entity_type="reconciliation_result",
            entity_id=str(result_id),
            sla_deadline=sla_deadline,
            severity="HIGH",
        )
        processed["reconciliation_results"] += 1

    pending_journal_count = conn.execute(
        """
        SELECT COUNT(*) FROM journal_entries
        WHERE status IN ('DRAFT', 'PENDING_APPROVAL')
        """
    ).fetchone()[0]
    processed["journals"] = int(pending_journal_count or 0)
    return processed
