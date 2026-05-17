from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from uuid import uuid4

import duckdb
from fastapi import HTTPException, status


def voucher(conn: duckdb.DuckDBPyConnection, document_number: str) -> dict:
    header = conn.execute(
        """
        SELECT id, document_number, document_type, entry_date, posting_date,
               document_date, reference, description, created_by, status,
               company_code, ledger_code
        FROM journal_entries
        WHERE document_number = ?
        """,
        [document_number],
    ).fetchone()
    if not header:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Journal document not found")
    lines = conn.execute(
        """
        SELECT jl.line_item_no, a.code, a.name, jl.posting_key, jl.debit,
               jl.credit, jl.currency, jl.memo, jl.cost_center_code,
               jl.profit_center_code, jl.internal_order_code
        FROM journal_lines jl
        JOIN accounts a ON a.id = jl.account_id
        WHERE jl.entry_id = ?
        ORDER BY COALESCE(jl.line_item_no, 999999), jl.id
        """,
        [header[0]],
    ).fetchall()
    return {
        "journal_entry_id": str(header[0]),
        "document_number": header[1],
        "document_type": header[2],
        "entry_date": header[3],
        "posting_date": header[4],
        "document_date": header[5],
        "reference": header[6],
        "description": header[7],
        "created_by": header[8],
        "status": header[9],
        "company_code": header[10],
        "ledger_code": header[11],
        "lines": [
            {
                "line_item_no": r[0],
                "account_code": r[1],
                "account_name": r[2],
                "posting_key": r[3],
                "debit": r[4],
                "credit": r[5],
                "currency": r[6],
                "memo": r[7],
                "cost_center_code": r[8],
                "profit_center_code": r[9],
                "internal_order_code": r[10],
            }
            for r in lines
        ],
    }


def generate_report(
    conn: duckdb.DuckDBPyConnection,
    *,
    report_type: str,
    period_from: date,
    period_to: date,
    ledger_code: str,
    generated_by: str,
) -> dict:
    rows = conn.execute(
        """
        SELECT je.document_number, je.entry_date, je.reference, a.code,
               a.name, jl.debit, jl.credit, jl.currency
        FROM journal_entries je
        JOIN journal_lines jl ON jl.entry_id = je.id
        JOIN accounts a ON a.id = jl.account_id
        WHERE je.status = 'POSTED'
          AND je.entry_date BETWEEN ? AND ?
          AND COALESCE(jl.ledger_code, je.ledger_code, 'VAS') = ?
        ORDER BY je.entry_date, je.document_number, jl.line_item_no
        """,
        [period_from, period_to, ledger_code],
    ).fetchall()
    payload = {
        "report_type": report_type.upper(),
        "period_from": period_from,
        "period_to": period_to,
        "ledger_code": ledger_code,
        "rows": [
            {
                "document_number": r[0],
                "entry_date": r[1],
                "reference": r[2],
                "account_code": r[3],
                "account_name": r[4],
                "debit": r[5],
                "credit": r[6],
                "currency": r[7],
            }
            for r in rows
        ],
    }
    checksum = hashlib.sha256(json.dumps(payload, default=str, sort_keys=True).encode()).hexdigest()
    run_id = uuid4()
    conn.execute(
        """
        INSERT INTO legal_report_runs (
            id, report_type, period_from, period_to, ledger_code,
            generated_by, generated_at, checksum, signoff_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'GENERATED')
        """,
        [
            run_id, payload["report_type"], period_from, period_to, ledger_code,
            generated_by, datetime.now(timezone.utc), checksum,
        ],
    )
    return {"run_id": str(run_id), "checksum": checksum, **payload}


def list_runs(conn: duckdb.DuckDBPyConnection, report_type: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, report_type, period_from, period_to, ledger_code,
               generated_by, generated_at, checksum, signoff_status
        FROM legal_report_runs
        WHERE report_type = ?
        ORDER BY generated_at DESC
        LIMIT 50
        """,
        [report_type.upper()],
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "report_type": r[1],
            "period_from": r[2],
            "period_to": r[3],
            "ledger_code": r[4],
            "generated_by": r[5],
            "generated_at": r[6],
            "checksum": r[7],
            "signoff_status": r[8],
        }
        for r in rows
    ]
