from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import duckdb
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BACKEND = os.path.join(ROOT, "backend")
SCRIPTS = os.path.join(ROOT, "scripts")
for path in (BACKEND, SCRIPTS):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault("JWT_SECRET", "test-secret-key-for-backend-tests")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("BENTOML_URL", "http://localhost:3000")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")

from app.db.migrations import create_all_tables
from app.db.seed import (
    _seed_accounts,
    _seed_ai_engine_config,
    _seed_approval_thresholds,
    _seed_blacklist_samples,
    _seed_co_master_data,
    _seed_controlling_structure,
    _seed_cost_elements,
    _seed_fi_organization,
    _seed_fiscal_periods,
    _seed_fiscal_year_variants,
    _seed_fx_rates,
    _seed_merchants,
    _seed_recon_tolerance,
    _seed_statistical_key_figures,
    _seed_tax_codes,
    _seed_users,
)
from app.schemas.ledger import JournalEntryCreate, JournalLineCreate


def _seed_base_data(conn):
    """Seed only master/config data — skip analytics to avoid DuckDB UPDATE constraint issues."""
    _seed_accounts(conn)
    _seed_users(conn)
    _seed_merchants(conn)
    _seed_fi_organization(conn)
    _seed_controlling_structure(conn)
    _seed_co_master_data(conn)
    _seed_cost_elements(conn)
    _seed_statistical_key_figures(conn)
    _seed_tax_codes(conn)
    _seed_fiscal_periods(conn)
    _seed_fiscal_year_variants(conn)  # AFTER fiscal_periods to backfill period_number/fiscal_year
    _seed_ai_engine_config(conn)
    _seed_approval_thresholds(conn)
    _seed_recon_tolerance(conn)
    _seed_blacklist_samples(conn)
    _seed_fx_rates(conn)


def _remove_pk_constraints(conn):
    """Recreate tables without PK constraints to work around DuckDB UPDATE + UUID PK bug.
    Preserves column DEFAULT values that CTAS would otherwise drop."""
    tables = [r[0] for r in conn.execute(
        "SELECT DISTINCT table_name FROM information_schema.table_constraints "
        "WHERE constraint_type = 'PRIMARY KEY' AND table_schema = 'main'"
    ).fetchall()]
    for table in tables:
        col_defaults = conn.execute(
            "SELECT column_name, column_default FROM information_schema.columns "
            "WHERE table_name = ? AND table_schema = 'main' AND column_default IS NOT NULL",
            [table],
        ).fetchall()
        conn.execute(f'CREATE TABLE "{table}__tmp" AS SELECT * FROM "{table}"')
        conn.execute(f'DROP TABLE "{table}"')
        conn.execute(f'ALTER TABLE "{table}__tmp" RENAME TO "{table}"')
        for col_name, col_default in col_defaults:
            try:
                conn.execute(f'ALTER TABLE "{table}" ALTER COLUMN "{col_name}" SET DEFAULT {col_default}')
            except Exception:
                pass


# ── Session-cached SQL dump of a fully-seeded DB ──────────────────────────────
# Each test still gets a fresh in-memory DuckDB (full isolation), but we avoid
# the cost of running create_all_tables + 16 seed functions per test by
# capturing the schema+data once per session and replaying via EXPORT/IMPORT.

_SCHEMA_CACHE: dict[str, str] = {}


def _build_template_dump(tmp_dir):
    """Build a fully-seeded DB once, EXPORT it to a directory, return path."""
    tpl = duckdb.connect(":memory:")
    create_all_tables(tpl)
    _remove_pk_constraints(tpl)
    _seed_base_data(tpl)
    dump_dir = str(tmp_dir / "seed_template")
    tpl.execute(f"EXPORT DATABASE '{dump_dir}'")
    tpl.close()
    return dump_dir


@pytest.fixture(scope="session")
def _template_dump_dir(tmp_path_factory):
    """Session-scoped: build the seed template once."""
    base = tmp_path_factory.mktemp("ptpl")
    return _build_template_dump(base)


@pytest.fixture()
def conn(_template_dump_dir):
    """Per-test fresh DB, imported from the cached dump (much faster than re-seeding)."""
    connection = duckdb.connect(":memory:")
    try:
        connection.execute(f"IMPORT DATABASE '{_template_dump_dir}'")
        yield connection
    finally:
        connection.close()


# Keep the slow path available for tests that need a custom seed
@pytest.fixture()
def conn_slow():
    connection = duckdb.connect(":memory:")
    create_all_tables(connection)
    _remove_pk_constraints(connection)
    _seed_base_data(connection)
    yield connection
    connection.close()


class MockPublisher:
    def __init__(self) -> None:
        self.events: list = []

    async def publish(self, event) -> None:
        self.events.append(event)

    async def get_last_event(self):
        return self.events[-1] if self.events else None


@pytest.fixture()
def publisher():
    return MockPublisher()


@pytest.fixture()
def settings():
    from app.core.config import Settings
    return Settings(
        jwt_secret="test-secret-key-for-backend-tests",
        jwt_algorithm="HS256",
        jwt_expire_minutes=30,
        bentoml_url="http://localhost:3000",
        redis_url="redis://localhost:6379/0",
    )


def get_account_id(conn: duckdb.DuckDBPyConnection, code: str) -> UUID:
    row = conn.execute("SELECT id FROM accounts WHERE code = ?", [code]).fetchone()
    assert row is not None, f"Account {code} not found in seeded data"
    return UUID(str(row[0]))


def make_journal_entry_create(
    conn: duckdb.DuckDBPyConnection,
    *,
    debit_code: str = "1121",
    credit_code: str = "331",
    amount: Decimal = Decimal("1000000"),
    currency: str = "VND",
    entry_date: date | None = None,
    reference: str = "TEST-JE-001",
    description: str = "Test journal entry",
    created_by: str = "finance@psp.vn",
) -> JournalEntryCreate:
    return JournalEntryCreate(
        entry_date=entry_date or date(2026, 5, 15),
        reference=reference,
        description=description,
        created_by=created_by,
        lines=[
            JournalLineCreate(
                account_id=get_account_id(conn, debit_code),
                debit=amount,
                credit=Decimal("0"),
                currency=currency,
                exchange_rate=Decimal("1"),
                memo=f"DR {debit_code}",
            ),
            JournalLineCreate(
                account_id=get_account_id(conn, credit_code),
                debit=Decimal("0"),
                credit=amount,
                currency=currency,
                exchange_rate=Decimal("1"),
                memo=f"CR {credit_code}",
            ),
        ],
    )


def create_transaction(
    conn: duckdb.DuckDBPyConnection,
    *,
    txn_ref: str = "TEST-TXN-001",
    amount: Decimal = Decimal("50000000"),
    currency: str = "VND",
    channel: str = "FIAT",
    direction: str = "INBOUND",
    counterparty_bank: str = "VCB",
    counterparty_account: str = "0123456789",
    txn_date: datetime | None = None,
    transaction_status: str = "RECEIVED",
    merchant_code: str | None = None,
    raw_payload: dict | None = None,
    pre_screen_result: str | None = None,
    risk_reason_codes: str | None = None,
) -> object:
    txn_id = uuid4()
    txn_date = txn_date or datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)

    conn.execute(
        """
        INSERT INTO transactions (
            id, txn_ref, txn_date, amount, currency, channel, direction,
            counterparty_bank, counterparty_account, raw_payload,
            merchant_code, pre_screen_result, risk_reason_codes,
            transaction_status, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            txn_id, txn_ref, txn_date, float(amount), currency, channel, direction,
            counterparty_bank, counterparty_account,
            json.dumps(raw_payload or {"test": True}),
            merchant_code, pre_screen_result, risk_reason_codes,
            transaction_status, datetime.now(timezone.utc),
        ],
    )

    class Txn:
        pass

    txn = Txn()
    txn.id = txn_id
    txn.txn_ref = txn_ref
    txn.txn_date = txn_date
    txn.amount = amount
    txn.currency = currency
    txn.channel = channel
    txn.direction = direction
    txn.counterparty_bank = counterparty_bank
    txn.counterparty_account = counterparty_account
    return txn


def create_bank_statement(
    conn: duckdb.DuckDBPyConnection,
    *,
    txn_date: date | None = None,
    amount: Decimal = Decimal("50000000"),
    bank_code: str = "VCB",
    currency: str = "VND",
    description: str = "TEST INBOUND",
    statement_ref: str | None = None,
    matched_status: str = "PENDING",
) -> UUID:
    statement_id = uuid4()
    txn_date = txn_date or date(2026, 5, 15)
    conn.execute(
        """
        INSERT INTO bank_statements (
            id, statement_ref, bank_code, txn_date, amount, currency,
            description, matched_status, imported_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            statement_id,
            statement_ref or f"STMT-{uuid4().hex[:8]}",
            bank_code, txn_date, float(amount), currency,
            description, matched_status, datetime.now(timezone.utc),
        ],
    )
    return statement_id
