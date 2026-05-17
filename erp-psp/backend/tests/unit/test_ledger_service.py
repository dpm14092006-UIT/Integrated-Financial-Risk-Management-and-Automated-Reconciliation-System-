from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import duckdb
import pytest

from app.db.migrations import create_all_tables
from app.schemas.ledger import JournalEntryCreate, JournalLineCreate
from app.services.governance_service import sign_report
from app.services.ledger_service import (
    approve_journal,
    close_fiscal_period,
    create_draft,
    get_report_drilldown,
    get_trial_balance,
    get_vas_report_package,
    post_journal_entry,
)


def _make_connection() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(":memory:")
    create_all_tables(conn)
    return conn


def _seed_accounts(conn: duckdb.DuckDBPyConnection) -> dict[str, uuid4]:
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
        ) VALUES (?, 'JOURNAL_ENTRY', 'VND', 0, 500000000, 5000000000, 10000000000, 'test', ?)
        """,
        [uuid4(), now],
    )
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
            [account_ids["bank"], "1121", "Cash at Bank VND", "ASSET", "VND", True, now],
            [account_ids["payable"], "331", "Merchant Payable", "LIABILITY", "VND", True, now],
            [account_ids["revenue"], "511", "Transaction Fee Revenue", "REVENUE", "VND", True, now],
            [account_ids["expense"], "621", "Operating Expense", "EXPENSE", "VND", True, now],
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


def test_missing_fiscal_period_blocks_posting() -> None:
    conn = _make_connection()
    accounts = _seed_accounts(conn)
    conn.execute("DELETE FROM fiscal_periods")

    entry = JournalEntryCreate(
        entry_date=date(2024, 1, 31),
        reference="PAY-005",
        description="Missing fiscal period",
        created_by="finance.user",
        lines=[
            JournalLineCreate(account_id=accounts["bank"], debit=Decimal("100"), credit=Decimal("0"), currency="VND"),
            JournalLineCreate(account_id=accounts["payable"], debit=Decimal("0"), credit=Decimal("100"), currency="VND"),
        ],
    )

    with pytest.raises(ValueError, match="No fiscal period configured"):
        post_journal_entry(conn, entry)


def test_locked_fiscal_period_blocks_posting() -> None:
    conn = _make_connection()
    accounts = _seed_accounts(conn)
    conn.execute("UPDATE fiscal_periods SET status = 'LOCKED'")

    entry = JournalEntryCreate(
        entry_date=date(2024, 1, 31),
        reference="PAY-006",
        description="Locked fiscal period",
        created_by="finance.user",
        lines=[
            JournalLineCreate(account_id=accounts["bank"], debit=Decimal("100"), credit=Decimal("0"), currency="VND"),
            JournalLineCreate(account_id=accounts["payable"], debit=Decimal("0"), credit=Decimal("100"), currency="VND"),
        ],
    )

    with pytest.raises(ValueError, match="Kh"):
        post_journal_entry(conn, entry)


def test_sod_matrix_blocks_chief_accountant_from_cfo_level_approval() -> None:
    conn = _make_connection()
    accounts = _seed_accounts(conn)

    draft = create_draft(
        conn,
        JournalEntryCreate(
            entry_date=date(2024, 1, 31),
            reference="SO-D-CFO-001",
            description="CFO level journal",
            created_by="finance.user",
            lines=[
                JournalLineCreate(account_id=accounts["bank"], debit=Decimal("11000000000"), credit=Decimal("0"), currency="VND"),
                JournalLineCreate(account_id=accounts["payable"], debit=Decimal("0"), credit=Decimal("11000000000"), currency="VND"),
            ],
        ),
        created_by="finance.user",
    )

    with pytest.raises(PermissionError, match="SoD violation"):
        approve_journal(conn, draft.id, approved_by="chief.user", approver_role="CHIEF_ACCOUNTANT")

    approved = approve_journal(conn, draft.id, approved_by="cfo.user", approver_role="CFO")
    assert approved.status == "POSTED"


def test_period_close_runs_checklist_and_locks_period() -> None:
    conn = _make_connection()
    accounts = _seed_accounts(conn)
    post_journal_entry(
        conn,
        JournalEntryCreate(
            entry_date=date(2024, 1, 31),
            reference="CLOSE-001",
            description="Close-ready journal",
            created_by="system",
            lines=[
                JournalLineCreate(account_id=accounts["bank"], debit=Decimal("1000"), credit=Decimal("0"), currency="VND"),
                JournalLineCreate(account_id=accounts["payable"], debit=Decimal("0"), credit=Decimal("1000"), currency="VND"),
            ],
        ),
        auto_post=True,
    )
    sign_report(conn, report_type="RECONCILIATION_SUMMARY", report_ref="2024-01", signed_off_by="chief.user")
    sign_report(conn, report_type="PERIOD_CLOSE_REPORT", report_ref="2024-01", signed_off_by="cfo.user")

    result = close_fiscal_period(conn, "2024-01", closed_by="chief.user", reason="Month-end close")

    assert result.status == "LOCKED"
    assert all(check.ok for check in result.checks)
    assert conn.execute("SELECT status FROM fiscal_periods WHERE period_name = '2024-01'").fetchone()[0] == "LOCKED"


def test_vas_package_and_report_drilldown_link_journal_to_transaction() -> None:
    conn = _make_connection()
    accounts = _seed_accounts(conn)
    conn.execute(
        """
        INSERT INTO transactions (
            id, txn_ref, txn_date, amount, currency, channel, direction, txn_type,
            transaction_status, ledger_status, risk_status, workflow_status, compliance_status, created_at
        ) VALUES (?, 'TRACE-TXN-001', ?, 1000, 'VND', 'FIAT', 'INBOUND', 'NORMAL',
                  'COMPLETED', 'POSTED', 'CLEARED', 'RESOLVED', 'NOT_APPLICABLE', ?)
        """,
        [uuid4(), datetime(2024, 1, 31, tzinfo=timezone.utc), datetime.now(timezone.utc)],
    )
    post_journal_entry(
        conn,
        JournalEntryCreate(
            entry_date=date(2024, 1, 31),
            reference="TRACE-TXN-001",
            description="Traceable transaction journal",
            created_by="system",
            lines=[
                JournalLineCreate(account_id=accounts["bank"], debit=Decimal("1000"), credit=Decimal("0"), currency="VND"),
                JournalLineCreate(account_id=accounts["payable"], debit=Decimal("0"), credit=Decimal("1000"), currency="VND"),
            ],
        ),
        auto_post=True,
    )

    package = get_vas_report_package(conn, from_date=date(2024, 1, 1), to_date=date(2024, 1, 31), currency="VND")
    drilldown = get_report_drilldown(
        conn,
        report_name="trial-balance",
        from_date=date(2024, 1, 1),
        to_date=date(2024, 1, 31),
        currency="VND",
        account_code="1121",
    )

    assert package.standard == "VAS"
    assert package.controls["trial_balance_balanced"] is True
    assert any(mapping.account_code == "1121" and mapping.vas_code == "B01-DN-110" for mapping in package.mappings)
    assert any(row.source_txn_ref == "TRACE-TXN-001" and row.source_table == "transactions" for row in drilldown.rows)
