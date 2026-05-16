from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import duckdb
import pytest
from fastapi import HTTPException

from app.db.migrations import create_all_tables
from app.schemas.finance import BillCreate
from app.services.ap_service import approve_bill, create_bill, mark_bill_paid


def _conn() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(":memory:")
    create_all_tables(conn)
    return conn


def _seed_accounting(conn: duckdb.DuckDBPyConnection) -> None:
    today = date.today()
    now = datetime.now(timezone.utc)
    conn.execute(
        "INSERT INTO company_codes (code, name, country, currency, is_active, created_at) VALUES ('PSP_VN', 'PSP Vietnam', 'VN', 'VND', TRUE, ?)",
        [now],
    )
    conn.execute(
        "INSERT INTO business_areas (code, name, company_code, is_active, created_at) VALUES ('PAYMENTS', 'Payments', 'PSP_VN', TRUE, ?)",
        [now],
    )
    conn.execute(
        """
        INSERT INTO fiscal_periods (id, period_name, start_date, end_date, status, created_at)
        VALUES (?, ?, ?, ?, 'OPEN', ?)
        """,
        [uuid4(), today.strftime("%Y-%m"), today.replace(day=1), today.replace(day=28), now],
    )
    conn.executemany(
        """
        INSERT INTO accounts (id, code, name, account_type, currency, is_active, created_at)
        VALUES (?, ?, ?, ?, 'VND', TRUE, ?)
        """,
        [
            [uuid4(), "1121", "Bank VND", "ASSET", now],
            [uuid4(), "331", "Vendor Payable", "LIABILITY", now],
            [uuid4(), "642", "Operating Expense", "EXPENSE", now],
        ],
    )
    conn.executemany(
        """
        INSERT INTO vendor_master (vendor_id, name, payment_terms_days, is_active, created_at)
        VALUES (?, ?, 30, TRUE, ?)
        """,
        [
            ["V001", "Vendor 001", now],
            ["V002", "Vendor 002", now],
        ],
    )
    conn.execute(
        """
        INSERT INTO approval_thresholds (
            id, entity_type, currency, auto_approve_limit, accountant_limit,
            chief_accountant_limit, cfo_required_above, updated_by, updated_at
        ) VALUES (?, 'BILL_PAYMENT', 'VND', 0, 500000000, 5000000000, 10000000000, 'test', ?)
        """,
        [uuid4(), now],
    )


def test_ap_bill_creator_cannot_approve_and_cfo_level_requires_cfo() -> None:
    conn = _conn()
    _seed_accounting(conn)
    bill = create_bill(
        conn,
        BillCreate(
            vendor_id="V001",
            vendor_name="Vendor 001",
            amount=Decimal("11000000000"),
            currency="VND",
            due_date=date.today(),
            bill_ref="BILL-SOD-001",
            category="OFFICE",
        ),
        created_by="finance@psp.vn",
    )

    with pytest.raises(HTTPException, match="creator cannot approve"):
        approve_bill(conn, bill.id, "finance@psp.vn", approver_role="CFO")

    with pytest.raises(HTTPException, match="not allowed"):
        approve_bill(conn, bill.id, "chief@psp.vn", approver_role="CHIEF_ACCOUNTANT")

    approved = approve_bill(conn, bill.id, "cfo@psp.vn", approver_role="CFO")
    assert approved.status == "POSTED"
    assert approved.approved_by == "cfo@psp.vn"


def test_ap_high_value_payment_creator_cannot_release_payment() -> None:
    conn = _conn()
    _seed_accounting(conn)
    bill = create_bill(
        conn,
        BillCreate(
            vendor_id="V002",
            vendor_name="Vendor 002",
            amount=Decimal("11000000000"),
            currency="VND",
            due_date=date.today(),
            bill_ref="BILL-SOD-002",
            category="OFFICE",
        ),
        created_by="finance@psp.vn",
    )
    approve_bill(conn, bill.id, "cfo@psp.vn", approver_role="CFO")

    with pytest.raises(HTTPException, match="creator cannot release"):
        mark_bill_paid(conn, bill.id, "finance@psp.vn", payer_role="CFO")

    paid = mark_bill_paid(conn, bill.id, "cfo@psp.vn", payer_role="CFO")
    assert paid.status == "PAID"
    assert paid.paid_by == "cfo@psp.vn"
