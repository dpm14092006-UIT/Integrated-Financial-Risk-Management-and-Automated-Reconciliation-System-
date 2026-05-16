from __future__ import annotations

import duckdb

from app.db import seed_analytics as seed_analytics_module
from app.db.seed import seed_psp_data


def _count(conn: duckdb.DuckDBPyConnection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] or 0)  # noqa: S608


def test_seed_psp_data_defaults_to_master_data_only() -> None:
    conn = duckdb.connect(":memory:")

    seed_psp_data(conn)

    assert _count(conn, "users") >= 6
    assert _count(conn, "accounts") > 0
    assert _count(conn, "company_codes") > 0
    assert _count(conn, "fiscal_periods") > 0
    assert _count(conn, "approval_thresholds") > 0

    assert _count(conn, "transactions") == 0
    assert _count(conn, "reconciliation_results") == 0
    assert _count(conn, "journal_entries") == 0
    assert _count(conn, "invoices") == 0
    assert _count(conn, "bills") == 0


def test_seed_psp_data_can_explicitly_enable_demo_seed(monkeypatch) -> None:
    conn = duckdb.connect(":memory:")
    calls: list[tuple[bool, bool]] = []

    def fake_seed_analytics(
        _conn: duckdb.DuckDBPyConnection,
        *,
        include_transactions: bool = True,
        include_documents: bool = True,
    ) -> None:
        calls.append((include_transactions, include_documents))

    monkeypatch.setattr(seed_analytics_module, "seed_analytics", fake_seed_analytics)

    seed_psp_data(conn, seed_analytics_data=True, seed_demo_documents=False)
    seed_psp_data(conn, seed_analytics_data=False, seed_demo_documents=True)

    assert calls == [(True, False), (False, True)]
