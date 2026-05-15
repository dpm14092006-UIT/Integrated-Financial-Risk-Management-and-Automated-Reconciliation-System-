from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import duckdb

from app.db.migrations import create_all_tables
from app.services.accounting_foundation_service import (
    create_cost_allocation_rule,
    create_fixed_asset,
    create_tax_document,
    run_cost_allocation,
    run_fixed_asset_depreciation,
)


def _conn() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(":memory:")
    create_all_tables(conn)
    _seed_minimal(conn)
    return conn


def _seed_minimal(conn: duckdb.DuckDBPyConnection) -> None:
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
    conn.executemany(
        """
        INSERT INTO accounts (id, code, name, account_type, currency, normal_balance, is_active, created_at)
        VALUES (?, ?, ?, ?, 'VND', ?, TRUE, ?)
        """,
        [
            [uuid4(), "131", "Receivable", "ASSET", "DEBIT", now],
            [uuid4(), "1388", "Other Receivable", "ASSET", "DEBIT", now],
            [uuid4(), "2111", "Fixed Asset", "ASSET", "DEBIT", now],
            [uuid4(), "2141", "Accumulated Depreciation", "ASSET", "CREDIT", now],
            [uuid4(), "331", "Payable", "LIABILITY", "CREDIT", now],
            [uuid4(), "3331", "VAT Payable", "LIABILITY", "CREDIT", now],
            [uuid4(), "642", "Compliance Cost", "EXPENSE", "DEBIT", now],
            [uuid4(), "943", "CO Allocation Clearing", "EXPENSE", "CREDIT", now],
        ],
    )
    conn.execute(
        """
        INSERT INTO fiscal_periods (id, period_name, start_date, end_date, status, created_at)
        VALUES (?, '2026-05', '2026-05-01', '2026-05-31', 'OPEN', ?)
        """,
        [uuid4(), now],
    )
    conn.executemany(
        """
        INSERT INTO cost_centers (code, name, company_code, responsible_person, is_active, created_at)
        VALUES (?, ?, 'PSP_VN', ?, TRUE, ?)
        """,
        [
            ["FIN", "Finance", "finance@psp.vn", now],
            ["RISK", "Risk", "risk@psp.vn", now],
        ],
    )
    conn.execute(
        """
        INSERT INTO tax_codes (code, name, tax_type, rate, payable_account_code, receivable_account_code, is_active, created_at)
        VALUES ('VAT10', 'VAT 10%', 'VAT_OUTPUT', 0.1, '3331', NULL, TRUE, ?)
        """,
        [now],
    )


def test_fixed_asset_depreciation_posts_balanced_journal() -> None:
    conn = _conn()
    create_fixed_asset(
        conn,
        asset_code="LAPTOP-001",
        name="Finance laptop",
        acquisition_date=date(2026, 5, 1),
        original_cost=Decimal("12000000"),
        useful_life_months=12,
        created_by="finance@psp.vn",
        cost_center_code="FIN",
    )

    result = run_fixed_asset_depreciation(conn, period_name="2026-05", run_by="chief@psp.vn")

    assert result["posted_count"] == 1
    assert conn.execute("SELECT COUNT(*) FROM journal_entries WHERE status = 'POSTED'").fetchone()[0] == 1
    assert conn.execute("SELECT accumulated_depreciation FROM fixed_assets WHERE asset_code = 'LAPTOP-001'").fetchone()[0] == Decimal("1000000.000000")


def test_tax_document_posts_vat_to_gl() -> None:
    conn = _conn()

    result = create_tax_document(
        conn,
        document_ref="INV-001",
        tax_code="VAT10",
        taxable_amount=Decimal("1000000"),
        source_document_type="invoice",
        created_by="finance@psp.vn",
    )

    assert result["tax_amount"] == Decimal("100000.00")
    assert conn.execute("SELECT COUNT(*) FROM tax_documents WHERE status = 'POSTED'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM journal_lines").fetchone()[0] == 2


def test_cost_allocation_run_posts_once_per_period() -> None:
    conn = _conn()
    create_cost_allocation_rule(
        conn,
        rule_code="ALLOC-RISK-10",
        name="Allocate shared platform cost",
        sender_cost_center="FIN",
        receiver_cost_center="RISK",
        allocation_basis="PERCENTAGE",
        allocation_value=Decimal("10"),
        created_by="chief@psp.vn",
    )

    result = run_cost_allocation(
        conn,
        rule_code="ALLOC-RISK-10",
        period_name="2026-05",
        base_amount=Decimal("5000000"),
        run_by="chief@psp.vn",
    )

    assert result["allocated_amount"] == Decimal("500000.00")
    assert conn.execute("SELECT COUNT(*) FROM cost_allocation_runs").fetchone()[0] == 1
