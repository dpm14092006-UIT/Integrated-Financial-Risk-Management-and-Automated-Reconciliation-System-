from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import duckdb
import pytest

from app.db.migrations import create_all_tables
from app.schemas.ledger import JournalEntryCreate, JournalLineCreate
from app.services.ledger_service import get_trial_balance, post_journal_entry


def _make_connection() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(":memory:")
    create_all_tables(conn)
    return conn


def _seed_accounts(conn: duckdb.DuckDBPyConnection) -> dict[str, uuid4]:
    account_ids = {
        "bank": uuid4(),
        "payable": uuid4(),
        "revenue": uuid4(),
        "expense": uuid4(),
    }
    conn.executemany(
        """
        INSERT INTO accounts (id, code, name, account_type, currency, is_active, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            [account_ids["bank"], "1121", "Cash at Bank VND", "ASSET", "VND", True, datetime.now(timezone.utc)],
            [account_ids["payable"], "331", "Merchant Payable", "LIABILITY", "VND", True, datetime.now(timezone.utc)],
            [account_ids["revenue"], "511", "Transaction Fee Revenue", "REVENUE", "VND", True, datetime.now(timezone.utc)],
            [account_ids["expense"], "621", "Operating Expense", "EXPENSE", "VND", True, datetime.now(timezone.utc)],
        ],
    )
    return account_ids


def test_balanced_entry_posts_successfully() -> None:
    conn = _make_connection()
    accounts = _seed_accounts(conn)

    entry = JournalEntryCreate(
        entry_date=date(2024, 1, 31),
        reference="PAY-001",
        description="Balanced payment posting",
        created_by="finance.user",
        lines=[
            JournalLineCreate(
                account_id=accounts["bank"],
                debit=Decimal("1000000"),
                credit=Decimal("0"),
                currency="VND",
                exchange_rate=Decimal("1"),
                memo="cash in",
            ),
            JournalLineCreate(
                account_id=accounts["payable"],
                debit=Decimal("0"),
                credit=Decimal("1000000"),
                currency="VND",
                exchange_rate=Decimal("1"),
                memo="merchant payable",
            ),
        ],
    )

    posted = post_journal_entry(conn, entry)

    assert posted.reference == "PAY-001"
    assert posted.status == "POSTED"
    assert len(posted.lines) == 2
    assert conn.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM journal_lines").fetchone()[0] == 2


def test_unbalanced_entry_raises_value_error() -> None:
    conn = _make_connection()
    accounts = _seed_accounts(conn)

    entry = JournalEntryCreate(
        entry_date=date(2024, 1, 31),
        reference="PAY-002",
        description="Unbalanced payment posting",
        created_by="finance.user",
        lines=[
            JournalLineCreate(
                account_id=accounts["bank"],
                debit=Decimal("1000000"),
                credit=Decimal("0"),
                currency="VND",
                exchange_rate=Decimal("1"),
            ),
            JournalLineCreate(
                account_id=accounts["payable"],
                debit=Decimal("0"),
                credit=Decimal("900000"),
                currency="VND",
                exchange_rate=Decimal("1"),
            ),
        ],
    )

    with pytest.raises(ValueError, match=r"Debit 1,000,000 \u2260 Credit 900,000"):
        post_journal_entry(conn, entry)


def test_both_debit_credit_raises_value_error() -> None:
    conn = _make_connection()
    accounts = _seed_accounts(conn)

    entry = JournalEntryCreate(
        entry_date=date(2024, 1, 31),
        reference="PAY-003",
        description="Invalid line",
        created_by="finance.user",
        lines=[
            JournalLineCreate(
                account_id=accounts["bank"],
                debit=Decimal("100"),
                credit=Decimal("50"),
                currency="VND",
                exchange_rate=Decimal("1"),
            ),
            JournalLineCreate(
                account_id=accounts["payable"],
                debit=Decimal("0"),
                credit=Decimal("150"),
                currency="VND",
                exchange_rate=Decimal("1"),
            ),
        ],
    )

    with pytest.raises(ValueError, match="cannot have both debit and credit > 0"):
        post_journal_entry(conn, entry)


def test_trial_balance_is_balanced_after_posts() -> None:
    conn = _make_connection()
    accounts = _seed_accounts(conn)

    posting = JournalEntryCreate(
        entry_date=date(2024, 1, 31),
        reference="PAY-004",
        description="Trial balance seed",
        created_by="finance.user",
        lines=[
            JournalLineCreate(
                account_id=accounts["bank"],
                debit=Decimal("250000"),
                credit=Decimal("0"),
                currency="VND",
                exchange_rate=Decimal("1"),
            ),
            JournalLineCreate(
                account_id=accounts["payable"],
                debit=Decimal("0"),
                credit=Decimal("250000"),
                currency="VND",
                exchange_rate=Decimal("1"),
            ),
        ],
    )
    post_journal_entry(conn, posting)

    trial_balance = get_trial_balance(conn, as_of=date(2024, 1, 31), currency="VND")

    assert trial_balance.is_balanced is True
    assert trial_balance.total_debit == trial_balance.total_credit
    assert trial_balance.total_debit == Decimal("250000")
    assert len(trial_balance.rows) >= 2
