"""Comprehensive tests for reconciliation_service — bank statement matching."""
from __future__ import annotations

import hashlib
import tempfile
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services.reconciliation_service import (
    build_match_key,
    ingest_bank_statement,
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


def _write_vcb_csv(tmp_path: Path, rows: list[dict]) -> Path:
    """Write a VCB-format CSV for ingest testing."""
    p = tmp_path / f"vcb_test_{uuid4().hex[:6]}.csv"
    lines = ["Ngày GD,Số tiền,Mô tả,Số CT"]
    for r in rows:
        lines.append(f"{r['date']},{r['amount']},{r['desc']},{r.get('ref', 'REF-001')}")
    p.write_text("\n".join(lines), encoding="utf-8")
    return p


class TestIngestBankStatement:
    def test_imports_valid_vcb_file(self, conn, tmp_path):
        csv_file = _write_vcb_csv(tmp_path, [
            {"date": "15/05/2026", "amount": "50000000", "desc": "Test payment IN", "ref": "VCB-INGEST-001"},
            {"date": "15/05/2026", "amount": "30000000", "desc": "Fee deduction", "ref": "VCB-INGEST-002"},
        ])
        result = ingest_bank_statement(conn, str(csv_file), "VCB", imported_by="ops@psp.vn")
        assert result.rows_imported == 2
        assert result.rows_skipped == 0
        assert result.bank_code == "VCB"

    def test_creates_bank_statement_rows(self, conn, tmp_path):
        csv_file = _write_vcb_csv(tmp_path, [
            {"date": "15/05/2026", "amount": "20000000", "desc": "IMPORT TEST ROW", "ref": "STMT-ROW-01"},
        ])
        before = conn.execute("SELECT COUNT(*) FROM bank_statements").fetchone()[0]
        ingest_bank_statement(conn, str(csv_file), "VCB", imported_by="ops@psp.vn")
        after = conn.execute("SELECT COUNT(*) FROM bank_statements").fetchone()[0]
        assert after > before

    def test_duplicate_file_import_raises(self, conn, tmp_path):
        csv_file = _write_vcb_csv(tmp_path, [
            {"date": "15/05/2026", "amount": "10000000", "desc": "Dup file test", "ref": "DUP-001"},
        ])
        ingest_bank_statement(conn, str(csv_file), "VCB", imported_by="ops@psp.vn")
        with pytest.raises(HTTPException) as exc_info:
            ingest_bank_statement(conn, str(csv_file), "VCB", imported_by="ops2@psp.vn")
        assert exc_info.value.status_code == 409

    def test_skips_rows_with_missing_amount(self, conn, tmp_path):
        p = tmp_path / "vcb_skip_test.csv"
        p.write_text(
            "Ngày GD,Số tiền,Mô tả,Số CT\n"
            "15/05/2026,,Missing amount row,SKIP-001\n"
            "15/05/2026,5000000,Valid row,SKIP-002\n",
            encoding="utf-8",
        )
        result = ingest_bank_statement(conn, str(p), "VCB", imported_by="ops@psp.vn")
        assert result.rows_imported == 1
        assert result.rows_skipped == 1

    def test_logs_import_in_statement_imports(self, conn, tmp_path):
        csv_file = _write_vcb_csv(tmp_path, [
            {"date": "15/05/2026", "amount": "40000000", "desc": "Log test", "ref": "LOG-001"},
        ])
        ingest_bank_statement(conn, str(csv_file), "VCB", imported_by="audit_test@psp.vn")
        log_count = conn.execute(
            "SELECT COUNT(*) FROM statement_imports WHERE imported_by = 'audit_test@psp.vn'"
        ).fetchone()[0]
        assert log_count >= 1

    def test_file_not_found_raises(self, conn):
        with pytest.raises(HTTPException) as exc_info:
            ingest_bank_statement(conn, "/nonexistent/path/file.csv", "VCB")
        assert exc_info.value.status_code == 404

    def test_skips_duplicate_rows_from_previous_import(self, conn, tmp_path):
        # Import a row once via file A, then import the same row via file B — second should be skipped
        file_a = tmp_path / "vcb_first_import.csv"
        file_a.write_text(
            "Ngày GD,Số tiền,Mô tả,Số CT\n"
            "15/05/2026,5000000,Duplicate row test,DUP-XFILE-001\n",
            encoding="utf-8",
        )
        file_b = tmp_path / "vcb_second_import.csv"
        file_b.write_text(
            "Ngày GD,Số tiền,Mô tả,Số CT\n"
            "15/05/2026,5000000,Duplicate row test,DUP-XFILE-001\n"
            "15/05/2026,9999999,Different row,DUP-XFILE-002\n",
            encoding="utf-8",
        )
        result_a = ingest_bank_statement(conn, str(file_a), "VCB", imported_by="ops@psp.vn")
        assert result_a.rows_imported == 1
        result_b = ingest_bank_statement(conn, str(file_b), "VCB", imported_by="ops@psp.vn")
        # Row with DUP-XFILE-001 already exists → skipped; DUP-XFILE-002 is new → imported
        assert result_b.rows_imported == 1
        assert result_b.rows_skipped == 1

    def test_imported_rows_have_pending_status(self, conn, tmp_path):
        csv_file = _write_vcb_csv(tmp_path, [
            {"date": "15/05/2026", "amount": "7000000", "desc": "Status check row", "ref": "ST-CHECK-001"},
        ])
        ingest_bank_statement(conn, str(csv_file), "VCB", imported_by="ops@psp.vn")
        rows = conn.execute(
            "SELECT matched_status FROM bank_statements WHERE description = 'Status check row'"
        ).fetchall()
        assert all(r[0] == "PENDING" for r in rows)

    def test_after_ingest_rows_available_for_reconciliation(self, conn, tmp_path):
        amount = Decimal("88000000")
        csv_file = _write_vcb_csv(tmp_path, [
            {"date": "15/05/2026", "amount": str(amount), "desc": "Recon after ingest", "ref": "RI-001"},
        ])
        ingest_bank_statement(conn, str(csv_file), "VCB", imported_by="ops@psp.vn")
        create_transaction(
            conn, txn_ref="RI-TXN-001",
            amount=amount,
            txn_date=datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc),
        )
        summary = run_reconciliation(conn, date(2026, 5, 15), date(2026, 5, 15), "VCB")
        assert summary.matched >= 1
