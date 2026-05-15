"""Comprehensive tests for reconciliation_service — bank statement matching."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services.reconciliation_service import (
    build_match_key,
    list_results,
    resolve_partial,
    run_reconciliation,
    save_result,
    save_unmatched,
)

from .conftest import create_bank_statement, create_transaction


class TestReconciliationMatching:
    def test_exact_match(self, conn):
        txn = create_transaction(
            conn, txn_ref="RECON-EXACT",
            amount=Decimal("50000000"),
            txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc),
        )
        create_bank_statement(
            conn, txn_date=date(2026, 5, 15),
            amount=Decimal("50000000"), bank_code="VCB",
        )
        summary = run_reconciliation(conn, date(2026, 5, 15), date(2026, 5, 15), "VCB")
        assert summary.matched >= 1

    def test_partial_match_within_tolerance(self, conn):
        create_transaction(
            conn, txn_ref="RECON-PARTIAL",
            amount=Decimal("50000000"),
            txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc),
        )
        create_bank_statement(
            conn, txn_date=date(2026, 5, 15),
            amount=Decimal("50100000"), bank_code="VCB",
        )
        summary = run_reconciliation(conn, date(2026, 5, 15), date(2026, 5, 15), "VCB")
        assert summary.partial >= 1 or summary.matched >= 1

    def test_unmatched_no_transactions(self, conn):
        create_bank_statement(
            conn, txn_date=date(2026, 5, 15),
            amount=Decimal("99999999"), bank_code="VCB",
            description="Orphan statement",
        )
        summary = run_reconciliation(conn, date(2026, 5, 15), date(2026, 5, 15), "VCB")
        assert summary.unmatched >= 1

    def test_no_double_matching(self, conn):
        create_transaction(
            conn, txn_ref="RECON-NODUP-1",
            amount=Decimal("50000000"),
            txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc),
        )
        create_bank_statement(
            conn, txn_date=date(2026, 5, 15),
            amount=Decimal("50000000"), bank_code="VCB",
        )
        create_bank_statement(
            conn, txn_date=date(2026, 5, 15),
            amount=Decimal("50000000"), bank_code="VCB",
        )
        summary = run_reconciliation(conn, date(2026, 5, 15), date(2026, 5, 15), "VCB")
        assert summary.matched <= 1

    def test_summary_counts_add_up(self, conn):
        create_transaction(
            conn, txn_ref="RECON-SUM",
            amount=Decimal("10000000"),
            txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc),
        )
        create_bank_statement(
            conn, txn_date=date(2026, 5, 15),
            amount=Decimal("10000000"), bank_code="VCB",
        )
        create_bank_statement(
            conn, txn_date=date(2026, 5, 15),
            amount=Decimal("99999"), bank_code="VCB",
        )
        summary = run_reconciliation(conn, date(2026, 5, 15), date(2026, 5, 15), "VCB")
        assert summary.total == summary.matched + summary.partial + summary.unmatched

    def test_chargeback_matches_by_original_ref(self, conn):
        create_transaction(
            conn, txn_ref="TXN-ORIG-CB",
            amount=Decimal("30000000"),
            txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc),
        )
        stmt_id = create_bank_statement(
            conn, txn_date=date(2026, 5, 15),
            amount=Decimal("30000000"), bank_code="VCB",
            description="Chargeback TXN-ORIG-CB dispute",
        )
        conn.execute(
            "UPDATE bank_statements SET txn_type = 'CHARGEBACK', original_ref = 'TXN-ORIG-CB' WHERE id = ?",
            [stmt_id],
        )
        summary = run_reconciliation(conn, date(2026, 5, 15), date(2026, 5, 15), "VCB")
        assert summary.matched >= 1


class TestBuildMatchKey:
    def test_normalization(self):
        key = build_match_key(Decimal("50000000.005"), "vnd", date(2026, 5, 15))
        assert "VND" in key
        assert "2026-05-15" in key
        assert "50000000.01" in key or "50000000.00" in key


class TestSaveResult:
    def test_save_new_result(self, conn):
        stmt_id = create_bank_statement(conn, amount=Decimal("1000"))
        result_id = save_result(
            conn, transaction_id=uuid4(), statement_id=stmt_id,
            match_type="MATCHED", difference_amount=Decimal("0"),
        )
        assert result_id is not None

    def test_update_existing_result(self, conn):
        stmt_id = create_bank_statement(conn, amount=Decimal("1000"))
        result_id_1 = save_result(
            conn, transaction_id=uuid4(), statement_id=stmt_id,
            match_type="PARTIAL", difference_amount=Decimal("50"),
        )
        result_id_2 = save_result(
            conn, transaction_id=uuid4(), statement_id=stmt_id,
            match_type="MATCHED", difference_amount=Decimal("0"),
        )
        assert result_id_1 == result_id_2

    def test_save_unmatched(self, conn):
        stmt_id = create_bank_statement(conn, amount=Decimal("5000"))
        result_id = save_unmatched(conn, stmt_id)
        row = conn.execute(
            "SELECT match_type FROM reconciliation_results WHERE id = ?",
            [result_id],
        ).fetchone()
        assert row[0] == "UNMATCHED"


class TestResolvePartial:
    def _create_partial_result(self, conn):
        txn = create_transaction(conn, txn_ref=f"RP-{uuid4().hex[:6]}")
        stmt_id = create_bank_statement(
            conn, txn_date=date(2026, 5, 15), amount=Decimal("50050000"),
        )
        result_id = save_result(
            conn, transaction_id=txn.id, statement_id=stmt_id,
            match_type="PARTIAL", difference_amount=Decimal("50000"),
            difference_reason="BANK_FEE",
        )
        return result_id

    def test_accept_creates_adjustment(self, conn):
        result_id = self._create_partial_result(conn)
        result = resolve_partial(conn, result_id, "accept", "finance@psp.vn")
        assert result.match_type == "MATCHED"
        adj = conn.execute(
            "SELECT COUNT(*) FROM journal_entries WHERE reference LIKE 'ADJ-%'"
        ).fetchone()
        assert adj[0] >= 1

    def test_reject_changes_to_unmatched(self, conn):
        result_id = self._create_partial_result(conn)
        result = resolve_partial(conn, result_id, "reject", "finance@psp.vn")
        assert result.match_type == "UNMATCHED"

    def test_manual_changes_to_pending_manual(self, conn):
        result_id = self._create_partial_result(conn)
        result = resolve_partial(conn, result_id, "manual", "finance@psp.vn")
        assert result.match_type == "PENDING_MANUAL"

    def test_accept_non_partial_fails(self, conn):
        stmt_id = create_bank_statement(conn, amount=Decimal("1000"))
        result_id = save_result(
            conn, transaction_id=uuid4(), statement_id=stmt_id,
            match_type="MATCHED", difference_amount=Decimal("0"),
        )
        with pytest.raises(HTTPException) as exc_info:
            resolve_partial(conn, result_id, "accept", "finance@psp.vn")
        assert exc_info.value.status_code == 409


class TestListResults:
    def test_with_status_filter(self, conn):
        stmt_id = create_bank_statement(conn, amount=Decimal("2000"))
        save_result(conn, None, stmt_id, "UNMATCHED", Decimal("0"))
        results = list_results(conn, status_filter="UNMATCHED")
        assert all(r.match_type == "UNMATCHED" for r in results)

    def test_returns_all_without_filter(self, conn):
        stmt_id = create_bank_statement(conn, amount=Decimal("3000"))
        save_result(conn, None, stmt_id, "UNMATCHED", Decimal("0"))
        results = list_results(conn)
        assert len(results) >= 1
