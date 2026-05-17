from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import duckdb
import pytest
from starlette.datastructures import UploadFile

from app.api.v1 import transactions as transactions_api
from app.db.migrations import create_all_tables


def _conn() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(":memory:")
    create_all_tables(conn)
    return conn


def _csv_upload(content: str) -> UploadFile:
    return UploadFile(file=io.BytesIO(content.encode("utf-8")), filename="ai_import_test.csv")


@pytest.mark.asyncio
async def test_import_csv_scores_and_routes_each_ai_risk_tier(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    conn = _conn()
    monkeypatch.setenv("JWT_SECRET", "test-secret")
    monkeypatch.chdir(tmp_path)

    async def fake_score_transactions_batch(conn, txn_ids, publisher, settings):
        results = []
        score_by_level = {"LOW": 0.10, "MEDIUM": 0.85, "HIGH": 0.95, "CRITICAL": 0.99}
        workflow_by_level = {
            "LOW": ("COMPLETED", "SCORED", "RESOLVED", "NOT_APPLICABLE"),
            "MEDIUM": ("ON_HOLD", "UNDER_REVIEW", "IN_WORKLIST", "NOT_APPLICABLE"),
            "HIGH": ("ON_HOLD", "UNDER_REVIEW", "CFO_REVIEW", "FLAGGED"),
            "CRITICAL": ("ON_HOLD", "UNDER_REVIEW", "CFO_REVIEW", "FLAGGED"),
        }
        for txn_id in txn_ids:
            raw_payload = conn.execute("SELECT raw_payload FROM transactions WHERE id = ?", [str(txn_id)]).fetchone()[0]
            expected = json.loads(raw_payload)["expected_risk_level"]
            score = score_by_level[expected]
            txn_status, risk_status, workflow_status, compliance_status = workflow_by_level[expected]
            conn.execute(
                """
                UPDATE transactions
                SET risk_score = ?, risk_reason_codes = ?, transaction_status = ?,
                    risk_status = ?, workflow_status = ?, compliance_status = ?
                WHERE id = ?
                """,
                [
                    score,
                    json.dumps([f"TEST_{expected}"]),
                    txn_status,
                    risk_status,
                    workflow_status,
                    compliance_status,
                    str(txn_id),
                ],
            )
            results.append(SimpleNamespace(score=score))
        return results

    monkeypatch.setattr(transactions_api, "score_transactions_batch", fake_score_transactions_batch)

    csv_text = "\n".join(
        [
            "txn_ref,txn_date,amount,currency,channel,direction,expected_risk_level",
            "AUTOLOW001,2026-05-16T09:00:00Z,100000,VND,FIAT,INBOUND,LOW",
            "AUTOMED001,2026-05-16T09:01:00Z,200000,VND,FIAT,INBOUND,MEDIUM",
            "AUTOHIGH001,2026-05-16T09:02:00Z,300000,VND,FIAT,OUTBOUND,HIGH",
            "AUTOCRIT001,2026-05-16T09:03:00Z,400000,VND,FIAT,OUTBOUND,CRITICAL",
        ]
    )

    upload = _csv_upload(csv_text)
    raw = await upload.read()
    import_batch_id = "TESTBATCH001"
    frame, parquet_path = transactions_api._stage_csv_import_as_parquet(raw, upload.filename, import_batch_id)

    result = await transactions_api._process_transaction_import_frame(
        conn=conn,
        file_name=upload.filename,
        import_batch_id=import_batch_id,
        parquet_path=parquet_path,
        frame=frame,
        publisher=SimpleNamespace(),
        settings=SimpleNamespace(),
        performed_by="finance@psp.vn",
    )

    assert result.imported == 4
    assert result.skipped == 0
    assert result.import_batch_id
    assert result.parquet_rows == 4
    assert result.parquet_path is not None
    assert Path(result.parquet_path).exists()
    assert result.low_auto_approved == 1
    assert result.medium_finance_review == 1
    assert result.high_cfo_review == 1
    assert result.critical_cfo_review == 1

    routed = {
        row[0]: row[1:]
        for row in conn.execute(
            """
            SELECT txn_ref, transaction_status, risk_status, workflow_status, compliance_status, risk_score
            FROM transactions
            ORDER BY txn_ref
            """
        ).fetchall()
    }
    assert routed["AUTOLOW001"] == ("COMPLETED", "SCORED", "RESOLVED", "NOT_APPLICABLE", 0.10)
    assert routed["AUTOMED001"] == ("ON_HOLD", "UNDER_REVIEW", "IN_WORKLIST", "NOT_APPLICABLE", 0.85)
    assert routed["AUTOHIGH001"] == ("ON_HOLD", "UNDER_REVIEW", "CFO_REVIEW", "FLAGGED", 0.95)
    assert routed["AUTOCRIT001"] == ("ON_HOLD", "UNDER_REVIEW", "CFO_REVIEW", "FLAGGED", 0.99)

    payload, classification = conn.execute(
        "SELECT raw_payload, classification FROM transactions WHERE txn_ref = 'AUTOLOW001'"
    ).fetchone()
    payload_json = json.loads(payload)
    assert classification == "TEST_IMPORT"
    assert payload_json["source"] == "transaction_import_csv"
    assert payload_json["import_batch_id"] == result.import_batch_id
    assert payload_json["parquet_path"] == result.parquet_path


def test_duplicate_txn_ref_gets_unique_import_suffix() -> None:
    conn = _conn()
    now = datetime.now(timezone.utc)
    transactions_api._insert_transaction_row(
        conn,
        {
            "id": conn.execute("SELECT uuid()").fetchone()[0],
            "txn_ref": "DUPLICATE-001",
            "txn_date": now,
            "value_date": now.date(),
            "amount": 100,
            "currency": "VND",
            "channel": "FIAT",
            "direction": "INBOUND",
            "txn_type": "NORMAL",
            "transaction_status": "COMPLETED",
            "ledger_status": "NONE",
            "risk_status": "SCORED",
            "workflow_status": "RESOLVED",
            "compliance_status": "NOT_APPLICABLE",
            "created_at": now,
        },
    )

    unique = transactions_api._unique_txn_ref(conn, "DUPLICATE-001", 2)

    assert unique.startswith("DUPLICATE-001-R")
    assert unique != "DUPLICATE-001"


def test_transaction_id_values_remain_uuid_compatible_after_import_helpers() -> None:
    conn = _conn()
    transaction_id = conn.execute("SELECT uuid()").fetchone()[0]
    assert UUID(str(transaction_id))


def test_import_job_updates_do_not_trip_duckdb_primary_key_limitation() -> None:
    conn = _conn()
    job_id = transactions_api._create_import_job(
        conn,
        file_name="job_test.csv",
        import_batch_id="JOBTEST001",
        parquet_path="data/transactions/imports/job_test.parquet",
        parquet_rows=500,
        created_by="finance@psp.vn",
    )

    transactions_api._update_import_job(
        conn,
        job_id,
        status="RUNNING",
        phase="scoring",
        imported=100,
        message="Scored 100/500 transactions",
    )
    transactions_api._update_import_job(
        conn,
        job_id,
        status="COMPLETED",
        phase="completed",
        imported=500,
        message="Import completed",
    )

    row = transactions_api._get_import_job(conn, job_id)
    assert row["status"] == "COMPLETED"
    assert row["phase"] == "completed"
    assert row["imported"] == 500
    assert conn.execute("SELECT COUNT(*) FROM transaction_import_jobs WHERE id = ?", [job_id]).fetchone()[0] == 1


def _insert_review_candidate(
    conn: duckdb.DuckDBPyConnection,
    txn_ref: str,
    risk_score: float,
    workflow_status: str,
    transaction_status: str = "ON_HOLD",
) -> str:
    now = datetime.now(timezone.utc)
    transaction_id = conn.execute("SELECT uuid()").fetchone()[0]
    transactions_api._insert_transaction_row(
        conn,
        {
            "id": transaction_id,
            "txn_ref": txn_ref,
            "txn_date": now,
            "value_date": now.date(),
            "amount": 100,
            "currency": "USD",
            "channel": "FIAT",
            "direction": "OUTBOUND",
            "txn_type": "NORMAL",
            "transaction_status": transaction_status,
            "ledger_status": "NONE",
            "risk_status": "UNDER_REVIEW",
            "workflow_status": workflow_status,
            "compliance_status": "FLAGGED",
            "risk_score": risk_score,
            "created_at": now,
        },
    )
    return str(transaction_id)


@pytest.mark.asyncio
async def test_reviewed_transactions_include_completed_manual_review_states() -> None:
    conn = _conn()
    now = datetime.now(timezone.utc)

    def insert_txn(txn_ref: str, risk_score: float, transaction_status: str, workflow_status: str) -> str:
        transaction_id = conn.execute("SELECT uuid()").fetchone()[0]
        transactions_api._insert_transaction_row(
            conn,
            {
                "id": transaction_id,
                "txn_ref": txn_ref,
                "txn_date": now,
                "value_date": now.date(),
                "amount": 100,
                "currency": "USD",
                "channel": "FIAT",
                "direction": "OUTBOUND",
                "txn_type": "NORMAL",
                "transaction_status": transaction_status,
                "ledger_status": "NONE",
                "risk_status": "SCORED",
                "workflow_status": workflow_status,
                "compliance_status": "NOT_APPLICABLE",
                "risk_score": risk_score,
                "created_at": now,
            },
        )
        return str(transaction_id)

    approved_id = insert_txn("REVIEW-APPROVED-001", 0.95, "COMPLETED", "RESOLVED")
    rejected_id = insert_txn("REVIEW-REJECTED-001", 0.97, "ON_HOLD", "ESCALATED")
    insert_txn("LOW-AUTO-RESOLVED-001", 0.10, "COMPLETED", "RESOLVED")

    all_reviewed = await transactions_api.list_reviewed_transactions(conn=conn, limit=20, offset=0, action="ALL")
    assert all_reviewed["total"] == 2
    actions_by_id = {str(item["id"]): item["review_action"] for item in all_reviewed["items"]}
    assert actions_by_id[approved_id] == "REVIEW_APPROVE"
    assert actions_by_id[rejected_id] == "REVIEW_REJECT"

    approved = await transactions_api.list_reviewed_transactions(conn=conn, limit=20, offset=0, action="APPROVE")
    assert approved["total"] == 1
    assert approved["items"][0]["txn_ref"] == "REVIEW-APPROVED-001"

    rejected = await transactions_api.list_reviewed_transactions(conn=conn, limit=20, offset=0, action="REJECT")
    assert rejected["total"] == 1
    assert rejected["items"][0]["txn_ref"] == "REVIEW-REJECTED-001"


@pytest.mark.asyncio
async def test_cfo_review_approve_moves_transaction_to_review_archive() -> None:
    conn = _conn()
    transaction_id = _insert_review_candidate(conn, "CFO-APPROVE-001", 0.95, "CFO_REVIEW")

    updated = await transactions_api.review_transaction(
        transaction_id=transaction_id,
        payload=transactions_api.ReviewRequest(action="APPROVE", notes="CFO approves high risk"),
        conn=conn,
        current_user={"sub": "cfo@psp.vn", "role": "CFO"},
    )

    assert updated["transaction_status"] == "COMPLETED"
    assert updated["workflow_status"] == "RESOLVED"
    audit = conn.execute(
        "SELECT action, performed_by, old_value, new_value FROM audit_trail WHERE entity_id = ?",
        [transaction_id],
    ).fetchone()
    assert audit == ("REVIEW_APPROVE", "cfo@psp.vn", "CFO_REVIEW", "RESOLVED")

    reviewed = await transactions_api.list_reviewed_transactions(conn=conn, limit=20, offset=0, action="APPROVE")
    assert reviewed["total"] == 1
    assert reviewed["items"][0]["txn_ref"] == "CFO-APPROVE-001"


@pytest.mark.asyncio
async def test_cfo_review_reject_moves_transaction_to_compliance_archive() -> None:
    conn = _conn()
    transaction_id = _insert_review_candidate(conn, "CFO-REJECT-001", 0.99, "CFO_REVIEW")

    updated = await transactions_api.review_transaction(
        transaction_id=transaction_id,
        payload=transactions_api.ReviewRequest(action="REJECT", notes="CFO rejects critical risk"),
        conn=conn,
        current_user={"sub": "cfo@psp.vn", "role": "CFO"},
    )

    assert updated["workflow_status"] == "ESCALATED"
    assert updated["risk_status"] == "UNDER_REVIEW"
    assert updated["compliance_status"] == "FLAGGED"

    reviewed = await transactions_api.list_reviewed_transactions(conn=conn, limit=20, offset=0, action="REJECT")
    assert reviewed["total"] == 1
    assert reviewed["items"][0]["review_action"] == "REVIEW_REJECT"


@pytest.mark.asyncio
async def test_cfo_can_review_critical_transaction_in_compliance_review_state() -> None:
    conn = _conn()
    transaction_id = _insert_review_candidate(conn, "CFO-CRITICAL-COMPLIANCE-001", 0.99, "COMPLIANCE_REVIEW")

    updated = await transactions_api.review_transaction(
        transaction_id=transaction_id,
        payload=transactions_api.ReviewRequest(action="APPROVE", notes="CFO approves critical item from monitor"),
        conn=conn,
        current_user={"sub": "cfo@psp.vn", "role": "CFO"},
    )

    assert updated["transaction_status"] == "COMPLETED"
    assert updated["workflow_status"] == "RESOLVED"
    audit = conn.execute(
        "SELECT action, performed_by, old_value, new_value FROM audit_trail WHERE entity_id = ?",
        [transaction_id],
    ).fetchone()
    assert audit == ("REVIEW_APPROVE", "cfo@psp.vn", "COMPLIANCE_REVIEW", "RESOLVED")


@pytest.mark.asyncio
async def test_review_rejects_wrong_role_and_invalid_action() -> None:
    conn = _conn()
    high_id = _insert_review_candidate(conn, "HIGH-FINANCE-BLOCKED-001", 0.95, "CFO_REVIEW")
    medium_id = _insert_review_candidate(conn, "MEDIUM-CFO-BLOCKED-001", 0.85, "IN_WORKLIST")

    with pytest.raises(transactions_api.HTTPException) as finance_error:
        await transactions_api.review_transaction(
            transaction_id=high_id,
            payload=transactions_api.ReviewRequest(action="APPROVE"),
            conn=conn,
            current_user={"sub": "finance@psp.vn", "role": "FINANCE"},
        )
    assert finance_error.value.status_code == 403

    with pytest.raises(transactions_api.HTTPException) as cfo_error:
        await transactions_api.review_transaction(
            transaction_id=medium_id,
            payload=transactions_api.ReviewRequest(action="APPROVE"),
            conn=conn,
            current_user={"sub": "cfo@psp.vn", "role": "CFO"},
        )
    assert cfo_error.value.status_code == 403

    with pytest.raises(transactions_api.HTTPException) as action_error:
        await transactions_api.review_transaction(
            transaction_id=high_id,
            payload=transactions_api.ReviewRequest(action="HOLD"),
            conn=conn,
            current_user={"sub": "cfo@psp.vn", "role": "CFO"},
        )
    assert action_error.value.status_code == 400


@pytest.mark.asyncio
async def test_review_rejects_terminal_transactions() -> None:
    conn = _conn()
    approved_id = _insert_review_candidate(
        conn,
        "ALREADY-APPROVED-001",
        0.95,
        "RESOLVED",
        transaction_status="COMPLETED",
    )
    escalated_id = _insert_review_candidate(conn, "ALREADY-ESCALATED-001", 0.99, "ESCALATED")

    for transaction_id in (approved_id, escalated_id):
        with pytest.raises(transactions_api.HTTPException) as exc:
            await transactions_api.review_transaction(
                transaction_id=transaction_id,
                payload=transactions_api.ReviewRequest(action="APPROVE"),
                conn=conn,
                current_user={"sub": "cfo@psp.vn", "role": "CFO"},
            )
        assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_delete_transaction_voids_row_instead_of_removing_it() -> None:
    conn = _conn()
    txn_id = _insert_review_candidate(conn, "VOID-ME-001", 0.20, "NONE", transaction_status="RECEIVED")

    result = await transactions_api.delete_transaction(
        transaction_id=txn_id,
        reason="duplicate import",
        conn=conn,
        current_user={"sub": "finance@psp.vn", "role": "FINANCE"},
    )

    assert result == {"deleted": True}
    row = conn.execute(
        "SELECT transaction_status, workflow_status FROM transactions WHERE id = ?",
        [txn_id],
    ).fetchone()
    assert row == ("VOIDED", "RESOLVED")
    assert conn.execute("SELECT COUNT(*) FROM transactions WHERE id = ?", [txn_id]).fetchone()[0] == 1
    event = conn.execute(
        "SELECT event_type, old_status, new_status, performed_by FROM transaction_events WHERE transaction_id = ? ORDER BY created_at DESC LIMIT 1",
        [txn_id],
    ).fetchone()
    assert event == ("VOID", "RECEIVED", "VOIDED", "finance@psp.vn")


@pytest.mark.asyncio
async def test_review_updates_same_row_without_reinsert() -> None:
    conn = _conn()
    txn_id = _insert_review_candidate(conn, "REVIEW-STABLE-001", 0.95, "CFO_REVIEW")
    created_at = conn.execute("SELECT created_at FROM transactions WHERE id = ?", [txn_id]).fetchone()[0]

    updated = await transactions_api.review_transaction(
        transaction_id=txn_id,
        payload=transactions_api.ReviewRequest(action="APPROVE", notes="stable row"),
        conn=conn,
        current_user={"sub": "cfo@psp.vn", "role": "CFO"},
    )

    assert str(updated["id"]) == txn_id
    row = conn.execute(
        "SELECT created_at, transaction_status, workflow_status FROM transactions WHERE id = ?",
        [txn_id],
    ).fetchone()
    assert row == (created_at, "COMPLETED", "RESOLVED")
    assert conn.execute("SELECT COUNT(*) FROM transactions WHERE id = ?", [txn_id]).fetchone()[0] == 1


@pytest.mark.asyncio
async def test_reverse_transaction_creates_reversal_and_marks_original() -> None:
    conn = _conn()
    txn_id = _insert_review_candidate(conn, "REVERSIBLE-001", 0.10, "RESOLVED", transaction_status="COMPLETED")

    reversal = await transactions_api.reverse_transaction(
        transaction_id=txn_id,
        payload=transactions_api.TransactionReverseRequest(reason="manual reversal"),
        conn=conn,
        current_user={"sub": "finance@psp.vn", "role": "FINANCE"},
    )

    original = conn.execute(
        "SELECT transaction_status, workflow_status FROM transactions WHERE id = ?",
        [txn_id],
    ).fetchone()
    assert original == ("REVERSED", "RESOLVED")
    assert reversal["txn_type"] == "REVERSAL"
    assert reversal["original_txn_ref"] == "REVERSIBLE-001"
    assert reversal["transaction_status"] == "REVERSED"
    assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 2


@pytest.mark.asyncio
async def test_transaction_timeline_returns_recorded_events() -> None:
    conn = _conn()
    txn_id = _insert_review_candidate(conn, "TIMELINE-001", 0.85, "IN_WORKLIST")

    await transactions_api.review_transaction(
        transaction_id=txn_id,
        payload=transactions_api.ReviewRequest(action="REJECT", notes="escalate"),
        conn=conn,
        current_user={"sub": "chief@psp.vn", "role": "CHIEF_ACCOUNTANT"},
    )

    timeline = await transactions_api.get_transaction_timeline(transaction_id=txn_id, conn=conn)

    assert len(timeline) >= 1
    assert timeline[0].event_type == "REVIEW_REJECT"
