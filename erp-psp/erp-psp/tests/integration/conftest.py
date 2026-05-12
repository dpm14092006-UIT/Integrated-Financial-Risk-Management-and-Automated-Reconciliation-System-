from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for path in (BACKEND, SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.db.migrations import create_all_tables
from app.db.seed import seed_psp_data


@pytest.fixture()
def conn():
    connection = duckdb.connect(":memory:")
    create_all_tables(connection)
    seed_psp_data(connection)
    yield connection
    connection.close()


class MockPublisher:
    def __init__(self) -> None:
        self.events = []

    async def publish(self, event) -> None:
        self.events.append(event)

    async def get_last_event(self):
        return self.events[-1] if self.events else None


def create_transaction(
    conn,
    txn_ref: str = "TEST-001",
    amount: Decimal = Decimal("50000000"),
    txn_date: datetime | None = None,
):
    txn_id = uuid4()
    txn_date = txn_date or datetime(2024, 1, 15, 10, 0, tzinfo=timezone.utc)
    conn.execute(
        """
        INSERT INTO transactions (
            id, txn_ref, txn_date, amount, currency, channel, direction,
            counterparty_bank, counterparty_account, status, raw_payload, created_at
        )
        VALUES (?, ?, ?, ?, 'VND', 'FIAT', 'INBOUND', 'VCB', '0123456789', 'POSTED', ?, ?)
        """,
        [txn_id, txn_ref, txn_date, amount, json.dumps({"test": True}), datetime.now(timezone.utc)],
    )
    return _txn_obj(txn_id, txn_ref, txn_date, amount)


def create_bank_statement(conn, txn_date, amount: Decimal = Decimal("50000000")) -> UUID:
    statement_id = uuid4()
    conn.execute(
        """
        INSERT INTO bank_statements (
            id, statement_ref, bank_code, txn_date, amount, currency,
            description, matched_status, imported_at
        )
        VALUES (?, 'STMT-001', 'VCB', ?, ?, 'VND', 'TEST INBOUND', 'PENDING', ?)
        """,
        [statement_id, txn_date, amount, datetime.now(timezone.utc)],
    )
    return statement_id


def _txn_obj(txn_id: UUID, txn_ref: str, txn_date: datetime, amount: Decimal):
    class Txn:
        pass

    txn = Txn()
    txn.id = txn_id
    txn.txn_ref = txn_ref
    txn.txn_date = txn_date
    txn.amount = amount
    txn.currency = "VND"
    txn.channel = "FIAT"
    txn.direction = "INBOUND"
    txn.counterparty_bank = "VCB"
    txn.counterparty_account = "0123456789"
    return txn
