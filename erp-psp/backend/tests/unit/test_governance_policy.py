from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import duckdb
import pytest

from app.db.migrations import create_all_tables
from app.services import governance_service, str_service
from app.services.ledger_service import close_fiscal_period


def _make_connection() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(":memory:")
    create_all_tables(conn)
    return conn


def _seed_period_context(conn: duckdb.DuckDBPyConnection) -> None:
    now = datetime.now(timezone.utc)
    conn.execute(
        """
        INSERT INTO company_codes (code, name, country, currency, is_active, created_at)
        VALUES ('PSP_VN', 'PSP Vietnam', 'VN', 'VND', TRUE, ?)
        """,
        [now],
    )
    conn.execute(
        """
        INSERT INTO business_areas (code, name, company_code, is_active, created_at)
        VALUES ('PAYMENTS', 'Payments', 'PSP_VN', TRUE, ?)
        """,
        [now],
    )
    conn.execute(
        """
        INSERT INTO fiscal_periods (id, period_name, start_date, end_date, status, created_at)
        VALUES (?, '2024-01', '2024-01-01', '2024-01-31', 'OPEN', ?)
        """,
        [uuid4(), now],
    )
    conn.execute(
        """
        INSERT INTO approval_thresholds (
            id, entity_type, currency, auto_approve_limit, accountant_limit,
            chief_accountant_limit, cfo_required_above, updated_by, updated_at
        ) VALUES (?, 'JOURNAL_ENTRY', 'VND', 0, 10000000, 100000000, 1000000000, 'seed', ?)
        """,
        [uuid4(), now],
    )


def _seed_transaction(conn: duckdb.DuckDBPyConnection, *, amount: Decimal = Decimal("2000000000")) -> str:
    txn_id = str(uuid4())
    now = datetime.now(timezone.utc)
    conn.execute(
        """
        INSERT INTO transactions (
            id, txn_ref, txn_date, value_date, amount, currency, channel, direction, txn_type,
            transaction_status, ledger_status, risk_status, workflow_status, compliance_status,
            created_at
        ) VALUES (?, ?, ?, ?, ?, 'VND', 'FIAT', 'INBOUND', 'NORMAL', 'RECEIVED', 'NONE', 'UNSCORED', 'NONE', 'NOT_APPLICABLE', ?)
        """,
        [txn_id, f"TXN-{txn_id[:8]}", now, now.date(), amount, now],
    )
    return txn_id


def test_risk_policy_is_configurable_and_persisted() -> None:
    conn = _make_connection()
    txn_id = _seed_transaction(conn)
    governance_service.upsert_risk_policy(
        conn,
        updated_by="cfo.user",
        low_max=0.20,
        medium_max=0.40,
        high_max=0.60,
        medium_sla_hours=12,
        high_sla_hours=6,
        critical_sla_hours=1,
        unmatched_recon_sla_hours=18,
    )
    risk_level, version = governance_service.score_to_risk_level(conn, 0.20)
    scored_at = datetime.now(timezone.utc)
    conn.execute(
        """
        INSERT INTO risk_scores (
            id, transaction_id, score, ml_score, rule_score, risk_level, reason_codes,
            model_version, is_fallback, scored_at, policy_version
        ) VALUES (?, ?, 0.20, NULL, 0.20, ?, '[]', 'policy-test', TRUE, ?, ?)
        """,
        [str(uuid4()), txn_id, risk_level, scored_at, version],
    )

    assert risk_level == "MEDIUM"
    stored = conn.execute(
        "SELECT risk_level, policy_version FROM risk_scores WHERE transaction_id = ?",
        [txn_id],
    ).fetchone()
    assert stored == ("MEDIUM", 2)


def test_override_requires_second_approval_for_compliance_scope() -> None:
    conn = _make_connection()
    override = governance_service.create_decision_override(
        conn,
        entity_type="transaction",
        entity_id=str(uuid4()),
        override_scope="COMPLIANCE_DECISION",
        action="APPROVE",
        requested_by="cfo.user",
        request_reason="Business justification documented",
        related_reason_codes=["BLACKLIST_OFAC"],
    )

    assert override["status"] == "PENDING_SECOND_APPROVAL"
    assert override["requires_second_approval"] is True

    with pytest.raises(ValueError, match="Second approver must differ"):
        governance_service.approve_decision_override(
            conn,
            override["id"],
            approved_by="cfo.user",
            approval_reason="same user not allowed",
        )

    approved = governance_service.approve_decision_override(
        conn,
        override["id"],
        approved_by="compliance.user",
        approval_reason="Regulatory review completed",
    )
    assert approved["status"] == "APPROVED"
    assert approved["approved_by"] == "compliance.user"


def test_period_close_requires_signoffs() -> None:
    conn = _make_connection()
    _seed_period_context(conn)

    with pytest.raises(ValueError, match="sign-off"):
        close_fiscal_period(
            conn,
            "2024-01",
            closed_by="chief.accountant",
            reason="Month end close",
        )

    governance_service.sign_report(
        conn,
        report_type="RECONCILIATION_SUMMARY",
        report_ref="2024-01",
        signed_off_by="chief.accountant",
    )
    governance_service.sign_report(
        conn,
        report_type="PERIOD_CLOSE_REPORT",
        report_ref="2024-01",
        signed_off_by="cfo.user",
    )

    result = close_fiscal_period(
        conn,
        "2024-01",
        closed_by="chief.accountant",
        reason="Month end close",
    )
    assert result.status == "LOCKED"


def test_submitted_str_becomes_immutable() -> None:
    conn = _make_connection()
    txn_id = _seed_transaction(conn, amount=Decimal("100000"))
    risk_score_id = str(uuid4())
    now = datetime.now(timezone.utc)
    conn.execute(
        """
        INSERT INTO risk_scores (
            id, transaction_id, score, ml_score, rule_score, risk_level, reason_codes,
            model_version, is_fallback, scored_at, policy_version
        ) VALUES (?, ?, 0.99, NULL, 0.99, 'CRITICAL', '[]', 'fallback', TRUE, ?, 1)
        """,
        [risk_score_id, txn_id, now],
    )

    draft = str_service.create_str_draft(
        conn,
        transaction_id=txn_id,
        risk_score_id=risk_score_id,
        submitted_by="compliance.maker",
    )
    str_service.submit_for_review(conn, draft["id"], reviewed_by="compliance.reviewer")
    str_service.approve_str(conn, draft["id"], approved_by="compliance.approver")
    submitted = str_service.mark_submitted(conn, draft["id"], submitted_by="compliance.submitter")

    assert submitted["status"] == "SUBMITTED"
    row = conn.execute(
        "SELECT immutable_after_submission FROM str_reports WHERE id = ?",
        [draft["id"]],
    ).fetchone()
    assert row == (True,)
