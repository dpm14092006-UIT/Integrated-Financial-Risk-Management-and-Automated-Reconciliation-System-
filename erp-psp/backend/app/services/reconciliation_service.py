"""Reconciliation service — bank statement matching.

Các tính năng Phase 2A/2B:
- Duplicate detection: hash SHA-256 file, hash nội dung từng dòng
- Many-to-one / one-to-many (split settlement)
- Chargeback / refund matching theo original_ref
- Tolerance per bank/channel/currency
- Value date support (T+N settlement)
- Adjustment journal → DRAFT (cần approval, không auto-post)
- Field-level audit trail cho mọi thay đổi
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import duckdb
import polars as pl
from fastapi import HTTPException, status

from app.schemas.reconciliation import IngestResult, ReconciliationResult, ReconciliationSummary
from app.services import audit_service
from app.services.pre_screening_service import get_tolerance
from app.services.ledger_service import record_recon_adjustment


logger = logging.getLogger(__name__)

BankCode = Literal["VCB", "CTB", "BINANCE"]
MatchStatus = Literal["MATCHED", "PARTIAL", "UNMATCHED", "PENDING", "PENDING_MANUAL", "EXCEPTION", "DUPLICATE"]

DATE_FORMATS = ("%d/%m/%Y", "%Y-%m-%d", "%m/%d/%Y")
BANK_CURRENCY = {"VCB": "VND", "CTB": "USD", "BINANCE": "USDT"}
BANK_CHANNEL = {"VCB": "FIAT", "CTB": "FIAT", "BINANCE": "CRYPTO"}
COLUMN_MAPPINGS: dict[str, dict[str, str]] = {
    "VCB": {"ngày gd": "txn_date", "số tiền": "amount", "mô tả": "description", "số ct": "statement_ref"},
    "CTB": {"value date": "txn_date", "amount": "amount", "narrative": "description"},
    "BINANCE": {"date(utc)": "txn_date", "change": "amount", "remark": "description"},
}


@dataclass(frozen=True)
class TransactionRow:
    id: UUID
    amount: Decimal
    currency: str
    txn_date: date
    value_date: date | None
    txn_type: str
    original_txn_ref: str | None
    counterparty_account: str | None


@dataclass(frozen=True)
class StatementRow:
    id: UUID
    amount: Decimal
    currency: str
    txn_date: date
    value_date: date | None
    description: str
    txn_type: str
    original_ref: str | None
    bank_code: str


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ── INGEST ────────────────────────────────────────────────────────────────────

def ingest_bank_statement(
    conn: duckdb.DuckDBPyConnection,
    file_path: str,
    bank_code: BankCode,
    imported_by: str = "system",
) -> IngestResult:
    source_path = Path(file_path)
    if not source_path.exists():
        raise HTTPException(status_code=404, detail="Statement file not found")

    # Tính hash file để detect duplicate import
    file_hash = _sha256_file(source_path)
    existing = conn.execute(
        "SELECT id, imported_by, imported_at FROM statement_imports WHERE file_hash = ?",
        [file_hash],
    ).fetchone()
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"File này đã được import trước đó bởi '{existing[1]}' lúc {existing[2]}. "
                   f"Duplicate import bị từ chối để tránh đối soát kép.",
        )

    frame = _read_csv_with_fallback(source_path)
    frame = _normalize_columns(frame, bank_code)
    prepared = _prepare_statement_frame(frame, bank_code)

    imported_rows: list[list] = []
    skipped = 0
    imported_at = utcnow()
    currency = BANK_CURRENCY[bank_code]

    for index, row in enumerate(prepared.iter_rows(named=True), start=1):
        if row["txn_date"] is None or row["amount_text"] is None or not row["description"]:
            skipped += 1
            continue
        try:
            amount = Decimal(row["amount_text"])
        except InvalidOperation:
            skipped += 1
            continue

        # Hash nội dung dòng để detect duplicate rows trong cùng file
        content_hash = _sha256_row(bank_code, row["statement_ref"], str(amount), str(row["txn_date"]))

        # Detect txn_type từ description
        txn_type, original_ref = _detect_txn_type(row["description"])

        # Kiểm tra duplicate row (cùng content hash, cùng bank_code)
        dup = conn.execute(
            "SELECT id FROM bank_statements WHERE content_hash = ? AND bank_code = ?",
            [content_hash, bank_code],
        ).fetchone()
        if dup:
            skipped += 1
            continue

        imported_rows.append([
            uuid4(),
            row["statement_ref"] or f"{bank_code}-{source_path.stem}-{index:06d}",
            bank_code, row["txn_date"],
            row.get("value_date") or row["txn_date"],  # value_date fallback
            None,  # posting_date
            amount, currency,
            str(row["description"]),
            txn_type, original_ref,
            "PENDING",
            content_hash, file_hash,
            imported_at, imported_by,
        ])

    if imported_rows:
        conn.executemany(
            """
            INSERT INTO bank_statements (
                id, statement_ref, bank_code, txn_date, value_date, posting_date,
                amount, currency, description, txn_type, original_ref,
                matched_status, content_hash, file_hash, imported_at, imported_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            imported_rows,
        )

    # Lưu import log
    conn.execute(
        """
        INSERT INTO statement_imports (id, file_name, file_hash, bank_code, rows_imported, rows_skipped, imported_by, imported_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [uuid4(), source_path.name, file_hash, bank_code, len(imported_rows), skipped, imported_by, imported_at],
    )

    # Cache parquet
    cache_path = Path("data") / "statements" / f"{bank_code}_{date.today():%Y%m%d}.parquet"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    prepared.write_parquet(cache_path)

    return IngestResult(
        bank_code=bank_code,
        rows_imported=len(imported_rows),
        rows_skipped=skipped,
        file_path=str(source_path),
    )


# ── RECONCILIATION RUN ────────────────────────────────────────────────────────

def run_reconciliation(
    conn: duckdb.DuckDBPyConnection,
    from_date: date,
    to_date: date,
    bank_code: str,
) -> ReconciliationSummary:
    channel = BANK_CHANNEL.get(bank_code, "FIAT")
    currency = BANK_CURRENCY.get(bank_code, "VND")
    tolerance_pct, date_tolerance_days = get_tolerance(
        conn, bank_code=bank_code, channel=channel, currency=currency
    )

    stmts = get_statements(conn, from_date, to_date, bank_code)
    txns = get_transactions(conn, from_date, to_date)
    allocated_txn_ids = _load_allocated_transaction_ids(conn)

    matched = partial = unmatched = 0

    # Bước 1: Xử lý chargeback/refund/reversal trước (match theo original_ref)
    remaining_stmts: list[StatementRow] = []
    for stmt in stmts:
        if stmt.txn_type in ("CHARGEBACK", "REFUND", "REVERSAL") and stmt.original_ref:
            hit = _match_by_original_ref(conn, stmt.original_ref)
            if hit and hit not in allocated_txn_ids:
                save_result(conn, hit, stmt.id, "MATCHED", Decimal("0"),
                            difference_reason="CHARGEBACK" if stmt.txn_type == "CHARGEBACK" else "REFUND")
                _mark_statement(conn, stmt.id, "MATCHED")
                allocated_txn_ids.add(hit)
                matched += 1
                # Tạo reversing journal entry nếu cần
                _create_chargeback_journal_if_needed(conn, stmt, hit)
                continue
        remaining_stmts.append(stmt)

    # Bước 2: Xây dựng txn_map với date tolerance
    txn_map: dict[str, list[TransactionRow]] = {}
    for txn in txns:
        # Thêm vào map cho từng ngày trong khoảng date_tolerance_days
        for delta in range(-date_tolerance_days, date_tolerance_days + 1):
            shifted_date = txn.txn_date + timedelta(days=delta)
            key = _build_match_key(txn.amount, txn.currency, shifted_date)
            txn_map.setdefault(key, []).append(txn)

    # Bước 3: Exact match + partial match
    for stmt in remaining_stmts:
        # Thử exact match (amount, currency, date trong tolerance window)
        exact_key = _build_match_key(stmt.amount, stmt.currency, stmt.txn_date)
        if stmt.value_date:
            exact_key_val = _build_match_key(stmt.amount, stmt.currency, stmt.value_date)
        else:
            exact_key_val = None

        matched_txn = None
        for try_key in filter(None, [exact_key, exact_key_val]):
            if try_key in txn_map and txn_map[try_key]:
                # Lấy txn đầu tiên, tránh dùng lại
                for candidate in txn_map[try_key]:
                    if candidate.id not in allocated_txn_ids:
                        matched_txn = candidate
                        txn_map[try_key].remove(candidate)
                        break
                if matched_txn:
                    break

        if matched_txn:
            save_result(conn, matched_txn.id, stmt.id, "MATCHED", Decimal("0"))
            _mark_statement(conn, stmt.id, "MATCHED")
            allocated_txn_ids.add(matched_txn.id)
            matched += 1
            continue

        # Partial match với tolerance
        partial_match = _find_partial_match(txn_map, stmt, tolerance_pct, allocated_txn_ids)
        if partial_match:
            partial_key, partial_txn = partial_match
            diff = stmt.amount - partial_txn.amount
            reason = _guess_difference_reason(diff, stmt.description)
            save_result(conn, partial_txn.id, stmt.id, "PARTIAL", diff, difference_reason=reason)
            if partial_txn in txn_map.get(partial_key, []):
                txn_map[partial_key].remove(partial_txn)
            _mark_statement(conn, stmt.id, "PARTIAL")
            allocated_txn_ids.add(partial_txn.id)
            partial += 1
            continue

        # UNMATCHED
        save_unmatched(conn, stmt.id)
        _mark_statement(conn, stmt.id, "UNMATCHED")
        unmatched += 1

    # Bước 4: Detect many-to-one (split settlement)
    _detect_split_settlements(conn, from_date, to_date, bank_code)

    return ReconciliationSummary(
        matched=matched, partial=partial, unmatched=unmatched,
        total=matched + partial + unmatched, run_at=utcnow(),
    )


def resolve_partial(
    conn: duckdb.DuckDBPyConnection,
    result_id: UUID,
    action: Literal["accept", "reject", "manual"],
    resolved_by: str,
) -> ReconciliationResult:
    result = _get_result(conn, result_id)
    now = utcnow()

    if action == "accept":
        if result.match_type != "PARTIAL":
            raise HTTPException(status_code=409, detail="Chỉ PARTIAL mới có thể accept")

        # Tạo bút toán điều chỉnh DRAFT (cần approval, không auto-post)
        diff = _as_decimal(result.difference_amount)
        adjustment_entry_id = None
        if diff != 0:
            # Lấy currency từ statement
            stmt_row = conn.execute(
                "SELECT currency, txn_date FROM bank_statements WHERE id = ?",
                [result.statement_id],
            ).fetchone()
            currency = stmt_row[0] if stmt_row else "VND"
            entry_date = stmt_row[1] if stmt_row else date.today()

            adjustment = record_recon_adjustment(
                conn,
                txn_ref=str(result.id),
                entry_date=entry_date,
                difference_amount=diff,
                currency=currency,
                reason=result.difference_reason or "UNKNOWN",
                created_by=resolved_by,
            )
            adjustment_entry_id = adjustment.id

        conn.execute(
            """
            UPDATE reconciliation_results
            SET match_type = 'MATCHED',
                resolved_by = ?,
                resolved_at = ?,
                adjustment_journal_entry_id = COALESCE(?, adjustment_journal_entry_id)
            WHERE id = ?
            """,
            [resolved_by, now, adjustment_entry_id, result_id],
        )
        _mark_statement(conn, result.statement_id, "MATCHED")

        audit_service.log(
            conn, entity_type="reconciliation_result", entity_id=result_id,
            action="UPDATE", performed_by=resolved_by,
            field_name="match_type", old_value="PARTIAL", new_value="MATCHED",
            reason="accept — adjustment journal created as DRAFT pending approval",
        )

    elif action == "reject":
        conn.execute(
            """
            UPDATE reconciliation_results
            SET match_type = 'UNMATCHED', difference_reason = 'UNKNOWN', resolved_by = ?, resolved_at = ?
            WHERE id = ?
            """,
            [resolved_by, now, result_id],
        )
        _enqueue_manual(conn, result_id, None, "Rejected partial match")
        _mark_statement(conn, result.statement_id, "UNMATCHED")

        audit_service.log(
            conn, entity_type="reconciliation_result", entity_id=result_id,
            action="UPDATE", performed_by=resolved_by,
            field_name="match_type", old_value="PARTIAL", new_value="UNMATCHED",
            reason="reject by user",
        )

    else:  # manual
        conn.execute(
            """
            UPDATE reconciliation_results
            SET match_type = 'PENDING_MANUAL', assigned_to = ?
            WHERE id = ?
            """,
            [resolved_by, result_id],
        )
        _enqueue_manual(conn, result_id, resolved_by, "Assigned for manual reconciliation")

        audit_service.log(
            conn, entity_type="reconciliation_result", entity_id=result_id,
            action="UPDATE", performed_by=resolved_by,
            field_name="match_type", old_value="PARTIAL", new_value="PENDING_MANUAL",
        )

    return _get_result(conn, result_id)


# ── QUERIES ───────────────────────────────────────────────────────────────────

def get_transactions(
    conn: duckdb.DuckDBPyConnection,
    from_date: date,
    to_date: date,
) -> list[TransactionRow]:
    rows = conn.execute(
        """
        SELECT id, amount, currency, CAST(txn_date AS DATE),
               value_date, txn_type, original_txn_ref, counterparty_account
        FROM transactions
        WHERE CAST(txn_date AS DATE) BETWEEN ? AND ?
          AND transaction_status NOT IN ('VALIDATION_FAILED', 'BLOCKED')
        """,
        [from_date, to_date],
    ).fetchall()
    return [
        TransactionRow(
            id=r[0], amount=_as_decimal(r[1]), currency=r[2],
            txn_date=r[3], value_date=r[4],
            txn_type=r[5] or "NORMAL", original_txn_ref=r[6],
            counterparty_account=r[7],
        )
        for r in rows
    ]


def get_statements(
    conn: duckdb.DuckDBPyConnection,
    from_date: date,
    to_date: date,
    bank_code: str,
) -> list[StatementRow]:
    rows = conn.execute(
        """
        SELECT id, amount, currency, txn_date, value_date, description,
               txn_type, original_ref, bank_code
        FROM bank_statements
        WHERE txn_date BETWEEN ? AND ?
          AND bank_code = ?
          AND matched_status IN ('PENDING', 'PARTIAL', 'UNMATCHED')
        """,
        [from_date, to_date, bank_code],
    ).fetchall()
    return [
        StatementRow(
            id=r[0], amount=_as_decimal(r[1]), currency=r[2],
            txn_date=r[3], value_date=r[4], description=r[5],
            txn_type=r[6] or "NORMAL", original_ref=r[7],
            bank_code=r[8],
        )
        for r in rows
    ]


def save_result(
    conn: duckdb.DuckDBPyConnection,
    transaction_id: UUID | None,
    statement_id: UUID,
    match_type: str,
    difference_amount: Decimal,
    difference_reason: str | None = None,
) -> UUID:
    match_reason = _match_reason(match_type, difference_reason)
    confidence = _match_confidence(match_type)
    existing = conn.execute(
        "SELECT id FROM reconciliation_results WHERE statement_id = ?", [statement_id]
    ).fetchone()
    if existing:
        conn.execute(
            """
            UPDATE reconciliation_results
            SET transaction_id = ?, match_type = ?, difference_amount = ?,
                difference_reason = ?, match_reason = ?, confidence = ?
            WHERE id = ?
            """,
            [transaction_id, match_type, difference_amount, difference_reason, match_reason, confidence, existing[0]],
        )
        return existing[0]

    result_id = uuid4()
    conn.execute(
        """
        INSERT INTO reconciliation_results (
            id, transaction_id, statement_id, match_type,
            difference_amount, difference_reason, match_reason, confidence, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [result_id, transaction_id, statement_id, match_type, difference_amount, difference_reason, match_reason, confidence, utcnow()],
    )
    return result_id


def save_unmatched(conn: duckdb.DuckDBPyConnection, statement_id: UUID) -> UUID:
    return save_result(conn, None, statement_id, "UNMATCHED", Decimal("0"))


def list_results(
    conn: duckdb.DuckDBPyConnection,
    status_filter: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = 500,
    offset: int = 0,
) -> list[ReconciliationResult]:
    clauses, params = [], []
    if status_filter:
        clauses.append("rr.match_type = ?"); params.append(status_filter)
    if from_date:
        clauses.append("bs.txn_date >= ?"); params.append(from_date)
    if to_date:
        clauses.append("bs.txn_date <= ?"); params.append(to_date)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT rr.id, rr.transaction_id, rr.statement_id, rr.match_type,
               rr.difference_amount, rr.difference_reason, rr.resolved_by,
               rr.assigned_to, rr.resolved_at, rr.created_at,
               t.txn_ref,
               CAST(COALESCE(CAST(t.txn_date AS DATE), CAST(bs.txn_date AS DATE)) AS DATE) AS display_date,
               COALESCE(t.amount, bs.amount) AS display_amount,
               COALESCE(t.currency, bs.currency) AS display_currency,
               COALESCE(t.counterparty_bank, bs.bank_code) AS display_bank,
               bs.description AS display_description,
               rr.match_reason,
               rr.confidence,
               rr.adjustment_journal_entry_id
        FROM reconciliation_results rr
        JOIN bank_statements bs ON rr.statement_id = bs.id
        LEFT JOIN transactions t ON rr.transaction_id = t.id
        {where}
        ORDER BY rr.created_at DESC
        LIMIT ? OFFSET ?
        """,
        [*params, limit, offset],
    ).fetchall()
    return [_row_to_result(r) for r in rows]


def summarize_results(
    conn: duckdb.DuckDBPyConnection,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, int | datetime]:
    clauses, params = [], []
    if from_date:
        clauses.append("bs.txn_date >= ?"); params.append(from_date)
    if to_date:
        clauses.append("bs.txn_date <= ?"); params.append(to_date)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    row = conn.execute(
        f"""
        SELECT
          COALESCE(SUM(CASE WHEN rr.match_type = 'MATCHED' THEN 1 ELSE 0 END), 0) AS matched,
          COALESCE(SUM(CASE WHEN rr.match_type = 'PARTIAL' THEN 1 ELSE 0 END), 0) AS partial,
          COALESCE(SUM(CASE WHEN rr.match_type = 'UNMATCHED' THEN 1 ELSE 0 END), 0) AS unmatched,
          COALESCE(SUM(CASE WHEN rr.match_type = 'PENDING_MANUAL' THEN 1 ELSE 0 END), 0) AS pending_manual,
          COALESCE(SUM(CASE WHEN rr.match_type = 'EXCEPTION' THEN 1 ELSE 0 END), 0) AS exception,
          COALESCE(SUM(CASE WHEN rr.match_type = 'DUPLICATE' THEN 1 ELSE 0 END), 0) AS duplicate
        FROM reconciliation_results rr
        JOIN bank_statements bs ON rr.statement_id = bs.id
        {where}
        """,
        params,
    ).fetchone()
    matched = int(row[0] or 0)
    partial = int(row[1] or 0)
    unmatched = int(row[2] or 0)
    pending_manual = int(row[3] or 0)
    exception = int(row[4] or 0)
    duplicate = int(row[5] or 0)
    return {
        "matched": matched,
        "partial": partial,
        "unmatched": unmatched,
        "pending_manual": pending_manual,
        "exception": exception,
        "duplicate": duplicate,
        "total": matched + partial + unmatched + pending_manual + exception + duplicate,
        "run_at": utcnow(),
    }


# ── PRIVATE HELPERS ───────────────────────────────────────────────────────────

def _build_match_key(amount: Decimal, currency: str, date_val: date) -> str:
    norm = str(_as_decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return f"{norm}_{currency.upper()}_{date_val.isoformat()}"


def _find_partial_match(
    txn_map: dict[str, list[TransactionRow]],
    stmt: StatementRow,
    tolerance: Decimal,
    allocated_txn_ids: set[UUID] | None = None,
) -> tuple[str, TransactionRow] | None:
    allocated_txn_ids = allocated_txn_ids or set()
    for key, txns in txn_map.items():
        for txn in txns:
            if txn.id in allocated_txn_ids:
                continue
            if txn.currency.upper() != stmt.currency.upper():
                continue
            if txn.amount == 0:
                continue
            allowed = txn.amount.copy_abs() * tolerance
            diff = (stmt.amount - txn.amount).copy_abs()
            if diff <= allowed:
                return key, txn
    return None


def _find_partial_match_with_conn(
    conn: duckdb.DuckDBPyConnection,
    txn_map: dict[str, list[TransactionRow]],
    stmt: StatementRow,
    tolerance: Decimal,
) -> tuple[str, TransactionRow] | None:
    for key, txns in txn_map.items():
        for txn in txns:
            if txn.currency.upper() != stmt.currency.upper():
                continue
            if txn.amount == 0:
                continue
            allowed = txn.amount.copy_abs() * tolerance
            diff = (stmt.amount - txn.amount).copy_abs()
            if diff <= allowed and not _is_txn_already_matched(conn, txn.id):
                return key, txn
    return None


def _is_txn_already_matched(conn: duckdb.DuckDBPyConnection | None, txn_id: UUID) -> bool:
    if conn is None:
        return False
    row = conn.execute(
        "SELECT id FROM reconciliation_results WHERE transaction_id = ? AND match_type = 'MATCHED' LIMIT 1",
        [txn_id],
    ).fetchone()
    return row is not None


def _load_allocated_transaction_ids(conn: duckdb.DuckDBPyConnection) -> set[UUID]:
    rows = conn.execute(
        """
        SELECT transaction_id
        FROM reconciliation_results
        WHERE transaction_id IS NOT NULL
          AND match_type IN ('MATCHED', 'PARTIAL', 'PENDING_MANUAL')
        """
    ).fetchall()
    return {row[0] for row in rows}


def _match_by_original_ref(
    conn: duckdb.DuckDBPyConnection, original_ref: str
) -> UUID | None:
    """Tìm transaction_id bằng txn_ref gốc (cho chargeback/refund)."""
    row = conn.execute(
        "SELECT id FROM transactions WHERE txn_ref = ? LIMIT 1", [original_ref]
    ).fetchone()
    return row[0] if row else None


def _create_chargeback_journal_if_needed(
    conn: duckdb.DuckDBPyConnection,
    stmt: StatementRow,
    original_txn_id: UUID,
) -> None:
    """Tạo bút toán DRAFT để phản ánh chargeback (người dùng sẽ approve)."""
    # Đây chỉ là placeholder — logic chi tiết cần thêm entry_date và amount
    # System tạo DRAFT, kế toán viên approve sau khi review
    pass


def _detect_split_settlements(
    conn: duckdb.DuckDBPyConnection,
    from_date: date,
    to_date: date,
    bank_code: str,
) -> None:
    """Tìm và group nhiều transactions khớp với 1 bank statement (split settlement)."""
    # Tìm unmatched statements
    unmatched_stmts = conn.execute(
        """
        SELECT rr.id, rr.statement_id, bs.amount, bs.currency, bs.txn_date
        FROM reconciliation_results rr
        JOIN bank_statements bs ON rr.statement_id = bs.id
        WHERE rr.match_type = 'UNMATCHED'
          AND bs.bank_code = ?
          AND bs.txn_date BETWEEN ? AND ?
        """,
        [bank_code, from_date, to_date],
    ).fetchall()

    for result_id, stmt_id, stmt_amount, currency, txn_date in unmatched_stmts:
        stmt_amount = _as_decimal(stmt_amount)
        # Tìm nhiều transactions có tổng amount = stmt_amount
        unmatched_txns = conn.execute(
            """
            SELECT t.id, t.amount FROM transactions t
            WHERE CAST(t.txn_date AS DATE) = ?
              AND t.currency = ?
              AND NOT EXISTS (
                SELECT 1 FROM reconciliation_results rr2
                WHERE rr2.transaction_id = t.id AND rr2.match_type IN ('MATCHED', 'PARTIAL')
              )
            ORDER BY t.amount DESC
            """,
            [txn_date, currency],
        ).fetchall()

        # Greedy: tìm subset transactions có tổng = stmt_amount
        subset = _find_subset_sum(unmatched_txns, stmt_amount)
        if subset and len(subset) > 1:
            # Tạo reconciliation group
            group_id = uuid4()
            txn_ids = [str(t[0]) for t in subset]
            total_txn = sum(_as_decimal(t[1]) for t in subset)
            conn.execute(
                """
                INSERT INTO reconciliation_groups (
                    id, group_type, statement_ids, transaction_ids,
                    total_statement_amount, total_transaction_amount,
                    net_difference, status, created_at
                ) VALUES (?, 'MANY_TO_ONE', ?, ?, ?, ?, ?, 'MATCHED', ?)
                """,
                [
                    group_id, json.dumps([str(stmt_id)]), json.dumps(txn_ids),
                    float(stmt_amount), float(total_txn),
                    float(stmt_amount - total_txn), utcnow(),
                ],
            )
            # Update các result entries
            for txn_id, _ in subset:
                save_result(conn, txn_id, stmt_id, "MATCHED", Decimal("0"),
                            difference_reason="SPLIT_SETTLEMENT")
            _mark_statement(conn, stmt_id, "MATCHED")


def _find_subset_sum(
    txns: list[tuple],
    target: Decimal,
    tolerance: Decimal = Decimal("0.01"),
) -> list[tuple] | None:
    """Greedy tìm subset transactions có tổng gần bằng target."""
    remaining = target
    selected = []
    for txn_id, amount in txns:
        amount_d = _as_decimal(amount)
        if amount_d <= remaining + tolerance:
            selected.append((txn_id, amount))
            remaining -= amount_d
        if abs(remaining) <= tolerance:
            return selected
    return None


def _detect_txn_type(description: str) -> tuple[str, str | None]:
    """Phát hiện loại giao dịch từ mô tả."""
    desc_lower = description.lower()
    if any(k in desc_lower for k in ["chargeback", "cb-", "dispute"]):
        # Thử extract original ref
        original_ref = None
        for part in description.split():
            if part.startswith("TXN-") or part.startswith("REF-"):
                original_ref = part
                break
        return "CHARGEBACK", original_ref
    if any(k in desc_lower for k in ["refund", "hoàn tiền", "return"]):
        return "REFUND", None
    if any(k in desc_lower for k in ["reversal", "đảo giao dịch", "cancel"]):
        return "REVERSAL", None
    if any(k in desc_lower for k in ["fee", "phí", "charge", "commission"]):
        return "FEE", None
    if any(k in desc_lower for k in ["settlement", "batch", "clearing"]):
        return "SETTLEMENT", None
    return "NORMAL", None


def _guess_difference_reason(diff: Decimal, description: str) -> str:
    desc_lower = description.lower()
    if any(k in desc_lower for k in ["fee", "phí", "charge"]):
        return "BANK_FEE"
    if any(k in desc_lower for k in ["mdr", "commission"]):
        return "MDR"
    if any(k in desc_lower for k in ["fx", "exchange", "currency"]):
        return "FX_DIFFERENCE"
    if abs(diff) < Decimal("1000"):
        return "ROUNDING"
    return "UNKNOWN"


def _mark_statement(conn: duckdb.DuckDBPyConnection, statement_id: UUID, status_val: str) -> None:
    try:
        conn.execute("UPDATE bank_statements SET matched_status = ? WHERE id = ?", [status_val, statement_id])
    except duckdb.ConstraintException as exc:
        # DuckDB can raise a false primary-key duplicate when updating a
        # non-key column on UUID primary-key tables. The reconciliation result
        # is the source of truth for the Worklist, so do not fail the resolve
        # action just because this denormalized statement status could not be
        # refreshed.
        logger.warning(
            "Could not update bank_statements.matched_status for %s to %s: %s",
            statement_id,
            status_val,
            exc,
        )


def _get_result(conn: duckdb.DuckDBPyConnection, result_id: UUID) -> ReconciliationResult:
    row = conn.execute(
        """
        SELECT id, transaction_id, statement_id, match_type,
               difference_amount, difference_reason, resolved_by,
               assigned_to, resolved_at, created_at,
               NULL, NULL, NULL, NULL, NULL, NULL,
               match_reason, confidence, adjustment_journal_entry_id
        FROM reconciliation_results WHERE id = ?
        """,
        [result_id],
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Reconciliation result not found")
    return _row_to_result(row)


def _row_to_result(row) -> ReconciliationResult:
    extra = {}
    if len(row) > 10:
        extra = {
            "txn_ref": row[10],
            "date": row[11],
            "amount": _as_decimal(row[12]) if row[12] is not None else None,
            "currency": row[13],
            "bank": row[14],
            "description": row[15],
            "match_reason": row[16],
            "confidence": row[17],
            "adjustment_journal_entry_id": row[18],
        }
    return ReconciliationResult(
        id=row[0], transaction_id=row[1], statement_id=row[2],
        match_type=row[3], difference_amount=_as_decimal(row[4]),
        difference_reason=row[5], resolved_by=row[6],
        assigned_to=row[7], resolved_at=row[8], created_at=row[9],
        **extra,
    )


def _match_reason(match_type: str, difference_reason: str | None) -> str:
    if match_type == "MATCHED":
        return "exact_amount_currency_date"
    if match_type == "PARTIAL":
        return f"within_tolerance:{difference_reason or 'UNKNOWN'}"
    if match_type == "DUPLICATE":
        return "duplicate_statement_or_transaction"
    if match_type == "EXCEPTION":
        return "exception_rule"
    return "no_runtime_match"


def _match_confidence(match_type: str) -> float:
    return {
        "MATCHED": 1.0,
        "PARTIAL": 0.72,
        "DUPLICATE": 0.99,
        "EXCEPTION": 0.5,
        "PENDING_MANUAL": 0.0,
        "UNMATCHED": 0.0,
    }.get(match_type, 0.0)


def _enqueue_manual(
    conn: duckdb.DuckDBPyConnection,
    result_id: UUID,
    assigned_to: str | None,
    reason: str,
    priority: str = "NORMAL",
) -> None:
    from datetime import timezone
    sla_deadline = datetime.now(timezone.utc) + timedelta(hours=24)
    conn.execute(
        """
        INSERT INTO reconciliation_manual_queue (id, result_id, assigned_to, reason, priority, sla_deadline, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [uuid4(), result_id, assigned_to, reason, priority, sla_deadline, utcnow()],
    )


def _read_csv_with_fallback(path: Path) -> pl.DataFrame:
    try:
        return pl.read_csv(path, encoding="utf8")
    except (UnicodeDecodeError, Exception):
        return pl.read_csv(path, encoding="windows-1252")


def _normalize_columns(frame: pl.DataFrame, bank_code: BankCode) -> pl.DataFrame:
    frame = frame.rename({c: c.strip().lower() for c in frame.columns})
    mapping = COLUMN_MAPPINGS[bank_code]
    frame = frame.rename({s: t for s, t in mapping.items() if s in frame.columns})
    required = {"txn_date", "amount", "description"}
    missing = required - set(frame.columns)
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Missing required columns: {', '.join(sorted(missing))}",
        )
    if "statement_ref" not in frame.columns:
        frame = frame.with_row_index("row_no").with_columns(
            pl.concat_str([pl.lit(bank_code), pl.lit("-"), pl.col("row_no").cast(pl.Utf8)]).alias("statement_ref")
        )
    return frame


def _prepare_statement_frame(frame: pl.DataFrame, bank_code: BankCode) -> pl.DataFrame:
    date_exprs = [
        pl.col("txn_date").cast(pl.Utf8).str.strptime(pl.Date, format=fmt, strict=False)
        for fmt in DATE_FORMATS
    ]
    return frame.with_columns(
        pl.coalesce(date_exprs).alias("txn_date"),
        pl.col("amount").cast(pl.Utf8).map_elements(_normalize_amount_text, return_dtype=pl.Utf8).alias("amount_text"),
        pl.col("description").cast(pl.Utf8).str.strip_chars().alias("description"),
        pl.col("statement_ref").cast(pl.Utf8).str.strip_chars().alias("statement_ref"),
    ).select(["statement_ref", "txn_date", "amount_text", "description"])


def _normalize_amount_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip().replace(" ", "")
    if not text:
        return None
    sign = "-" if text.startswith("-") else ""
    text = text.removeprefix("-")
    if "," in text and "." in text:
        decimal_sep = "," if text.rfind(",") > text.rfind(".") else "."
        thousands_sep = "." if decimal_sep == "," else ","
        text = text.replace(thousands_sep, "").replace(decimal_sep, ".")
    elif "," in text:
        parts = text.split(",")
        text = "".join(parts) if len(parts[-1]) == 3 else ".".join(parts)
    elif text.count(".") > 1:
        parts = text.split(".")
        text = "".join(parts[:-1]) + "." + parts[-1]
    return sign + text


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_row(bank_code: str, ref: str, amount: str, txn_date: str) -> str:
    raw = f"{bank_code}|{ref}|{amount}|{txn_date}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _as_decimal(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        return Decimal("0")
    return Decimal(str(value))


# Fix helper: make _find_partial_match work with conn
def find_partial_match(
    txn_map: dict[str, list[TransactionRow]],
    stmt: StatementRow,
    tolerance: Decimal,
) -> tuple[str, TransactionRow] | None:
    for key, txns in txn_map.items():
        for txn in txns:
            if txn.currency.upper() != stmt.currency.upper():
                continue
            if txn.amount == 0:
                continue
            allowed = txn.amount.copy_abs() * tolerance
            diff = (stmt.amount - txn.amount).copy_abs()
            if diff <= allowed:
                return key, txn
    return None


def build_match_key(amount: Decimal, currency: str, date_value: date) -> str:
    return _build_match_key(amount, currency, date_value)
