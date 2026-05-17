from __future__ import annotations

import duckdb

from app.db.migrations import create_all_tables


def test_create_all_tables_maps_legacy_invoice_statuses() -> None:
    conn = duckdb.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE invoices (
            id UUID PRIMARY KEY DEFAULT uuid(),
            invoice_ref VARCHAR,
            merchant_id VARCHAR NOT NULL,
            merchant VARCHAR,
            amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            due_date DATE NOT NULL,
            description VARCHAR NOT NULL,
            line_items VARCHAR NOT NULL DEFAULT '[]',
            status VARCHAR NOT NULL CHECK (status IN ('DRAFT', 'POSTED', 'SENT', 'PARTIAL', 'PAID', 'OVERDUE', 'CANCELLED', 'VOID')),
            payment_ref VARCHAR,
            paid_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        INSERT INTO invoices (id, invoice_ref, merchant_id, amount, currency, due_date, description, line_items, status)
        VALUES (uuid(), 'INV-LEGACY-1', 'M001', 100, 'VND', DATE '2026-05-01', 'legacy sent', '[]', 'SENT'),
               (uuid(), 'INV-LEGACY-2', 'M002', 200, 'VND', DATE '2026-05-01', 'legacy void', '[]', 'VOID')
        """
    )

    create_all_tables(conn)

    statuses = [row[0] for row in conn.execute("SELECT status FROM invoices ORDER BY invoice_ref").fetchall()]
    assert statuses == ["POSTED", "CANCELLED"]


def test_create_all_tables_maps_legacy_bill_statuses() -> None:
    conn = duckdb.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE bills (
            id UUID PRIMARY KEY DEFAULT uuid(),
            vendor_id VARCHAR NOT NULL,
            vendor_name VARCHAR NOT NULL,
            amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            due_date DATE NOT NULL,
            bill_ref VARCHAR UNIQUE NOT NULL,
            category VARCHAR NOT NULL,
            status VARCHAR NOT NULL CHECK (status IN ('DRAFT', 'APPROVED', 'POSTED', 'PARTIAL', 'PAID', 'CANCELLED', 'PENDING', 'VOID')),
            approved_by VARCHAR,
            approved_at TIMESTAMPTZ,
            paid_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        INSERT INTO bills (id, vendor_id, vendor_name, amount, currency, due_date, bill_ref, category, status, approved_by)
        VALUES (uuid(), 'V001', 'Vendor 1', 100, 'VND', DATE '2026-05-01', 'BILL-LEGACY-1', 'IT', 'PENDING', NULL),
               (uuid(), 'V002', 'Vendor 2', 200, 'VND', DATE '2026-05-01', 'BILL-LEGACY-2', 'IT', 'PENDING', 'chief@psp.vn'),
               (uuid(), 'V003', 'Vendor 3', 300, 'VND', DATE '2026-05-01', 'BILL-LEGACY-3', 'IT', 'VOID', NULL)
        """
    )

    create_all_tables(conn)

    statuses = [row[0] for row in conn.execute("SELECT status FROM bills ORDER BY bill_ref").fetchall()]
    assert statuses == ["DRAFT", "APPROVED", "CANCELLED"]


def test_create_all_tables_maps_legacy_transaction_statuses() -> None:
    conn = duckdb.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE transactions (
            id UUID PRIMARY KEY DEFAULT uuid(),
            txn_ref VARCHAR UNIQUE NOT NULL,
            txn_date TIMESTAMPTZ NOT NULL,
            value_date DATE,
            amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL,
            channel VARCHAR NOT NULL,
            direction VARCHAR NOT NULL,
            txn_type VARCHAR NOT NULL DEFAULT 'NORMAL',
            original_txn_ref VARCHAR,
            counterparty_bank VARCHAR,
            counterparty_account VARCHAR,
            merchant_code VARCHAR,
            transaction_status VARCHAR NOT NULL CHECK (transaction_status IN ('RECEIVED', 'VALIDATING', 'VALIDATION_FAILED', 'VALIDATED', 'PRE_SCREENING', 'BLOCKED', 'PROCESSING', 'ON_HOLD', 'COMPLETED', 'FAILED', 'CLOSED')),
            ledger_status VARCHAR NOT NULL DEFAULT 'NONE',
            risk_status VARCHAR NOT NULL DEFAULT 'UNSCORED',
            workflow_status VARCHAR NOT NULL DEFAULT 'NONE',
            compliance_status VARCHAR NOT NULL DEFAULT 'NOT_APPLICABLE',
            classification VARCHAR,
            pre_screen_result VARCHAR,
            risk_score DOUBLE,
            risk_reason_codes VARCHAR,
            sla_deadline TIMESTAMPTZ,
            assigned_to VARCHAR,
            raw_payload VARCHAR,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK (amount >= 0)
        )
        """
    )
    conn.execute(
        """
        INSERT INTO transactions (
            id, txn_ref, txn_date, amount, currency, channel, direction, transaction_status,
            ledger_status, risk_status, workflow_status, compliance_status, created_at
        )
        VALUES
            (uuid(), 'TXN-LEGACY-1', now(), 100, 'VND', 'FIAT', 'INBOUND', 'PRE_SCREENING', 'NONE', 'PRE_SCREENING', 'NONE', 'NOT_APPLICABLE', now()),
            (uuid(), 'TXN-LEGACY-2', now(), 100, 'VND', 'FIAT', 'INBOUND', 'FAILED', 'NONE', 'UNDER_REVIEW', 'ESCALATED', 'FLAGGED', now()),
            (uuid(), 'TXN-LEGACY-3', now(), 100, 'VND', 'FIAT', 'INBOUND', 'CLOSED', 'NONE', 'SCORED', 'RESOLVED', 'NOT_APPLICABLE', now())
        """
    )

    create_all_tables(conn)

    statuses = [row[0] for row in conn.execute("SELECT transaction_status FROM transactions ORDER BY txn_ref").fetchall()]
    assert statuses == ["ON_HOLD", "CANCELLED", "COMPLETED"]
