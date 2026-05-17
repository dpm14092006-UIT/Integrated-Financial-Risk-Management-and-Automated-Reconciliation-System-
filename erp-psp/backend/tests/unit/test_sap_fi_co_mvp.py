from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import duckdb
import pytest
from fastapi import HTTPException

from app.db.migrations import create_all_tables
from app.schemas.finance import BillCreate, InvoiceCreate
from app.services import credit_service, legal_report_service
from app.services.ap_service import approve_bill, create_bill, mark_bill_paid
from app.services.ar_service import create_invoice, mark_paid
from app.services.ledger_service import JournalLineInput, post_journal_entry
from app.services.ledger_service import get_trial_balance


def _conn() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(":memory:")
    create_all_tables(conn)
    _seed(conn)
    return conn


def _seed(conn: duckdb.DuckDBPyConnection) -> None:
    now = datetime.now(timezone.utc)
    today = date.today()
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
        INSERT INTO accounts (id, code, name, account_type, currency, normal_balance, is_active, created_at)
        VALUES (?, ?, ?, ?, 'VND', ?, TRUE, ?)
        """,
        [
            [uuid4(), "1121", "Bank VND", "ASSET", "DEBIT", now],
            [uuid4(), "131", "Receivable", "ASSET", "DEBIT", now],
            [uuid4(), "331", "Payable", "LIABILITY", "CREDIT", now],
            [uuid4(), "511", "Revenue", "REVENUE", "CREDIT", now],
            [uuid4(), "642", "Operating Expense", "EXPENSE", "DEBIT", now],
        ],
    )
    conn.execute(
        """
        INSERT INTO vendor_master (vendor_id, name, payment_terms_days, is_active, created_at)
        VALUES ('V001', 'Vendor 001', 30, TRUE, ?)
        """,
        [now],
    )
    conn.execute(
        """
        INSERT INTO customer_master (
            customer_id, name, company_code, credit_control_area, credit_limit,
            payment_terms_days, is_active, created_at, risk_category, payment_terms, credit_blocked
        ) VALUES ('M001', 'Merchant 001', 'PSP_VN', 'PSP_CREDIT', 1000, 30, TRUE, ?, 'LOW', 'NET30', FALSE)
        """,
        [now],
    )
    conn.execute(
        """
        INSERT INTO cost_centers (code, name, company_code, is_active, created_at)
        VALUES ('FIN', 'Finance', 'PSP_VN', TRUE, ?)
        """,
        [now],
    )
    for entity in ("JOURNAL_ENTRY", "BILL_PAYMENT"):
        conn.execute(
            """
            INSERT INTO approval_thresholds (
                id, entity_type, currency, auto_approve_limit, accountant_limit,
                chief_accountant_limit, cfo_required_above, updated_by, updated_at
            ) VALUES (?, ?, 'VND', 999999999, 999999999, 999999999, 999999999, 'test', ?)
            """,
            [uuid4(), entity, now],
        )


def test_document_number_posting_key_voucher_and_co_document() -> None:
    conn = _conn()
    journal = post_journal_entry(
        conn,
        entry_date=date.today(),
        reference="FI-CO-001",
        description="Cost center expense",
        created_by="system",
        lines=[
            JournalLineInput(account_code="642", debit=Decimal("100"), cost_center_code="FIN"),
            JournalLineInput(account_code="1121", credit=Decimal("100")),
        ],
        auto_post=True,
    )

    assert journal.document_number
    assert journal.document_type == "SA"
    assert journal.ledger_code == "VAS"
    line = conn.execute("SELECT posting_key, line_item_no, ledger_code FROM journal_lines WHERE entry_id = ? ORDER BY line_item_no", [journal.id]).fetchone()
    assert line == ("40", 1, "VAS")
    assert conn.execute("SELECT COUNT(*) FROM co_documents WHERE source_fi_document_number = ?", [journal.document_number]).fetchone()[0] == 1
    voucher = legal_report_service.voucher(conn, journal.document_number)
    assert voucher["document_number"] == journal.document_number
    assert voucher["lines"][0]["account_code"] == "642"


def test_number_range_is_scoped_by_document_type() -> None:
    conn = _conn()
    first_sa = post_journal_entry(
        conn,
        entry_date=date.today(),
        reference="NR-SA-001",
        description="SA first",
        created_by="system",
        document_type="SA",
        lines=[
            JournalLineInput(account_code="1121", debit=Decimal("10")),
            JournalLineInput(account_code="511", credit=Decimal("10")),
        ],
        auto_post=True,
    )
    first_kr = post_journal_entry(
        conn,
        entry_date=date.today(),
        reference="NR-KR-001",
        description="KR first",
        created_by="system",
        document_type="KR",
        lines=[
            JournalLineInput(account_code="642", debit=Decimal("5")),
            JournalLineInput(account_code="331", credit=Decimal("5")),
        ],
        auto_post=True,
    )
    second_sa = post_journal_entry(
        conn,
        entry_date=date.today(),
        reference="NR-SA-002",
        description="SA second",
        created_by="system",
        document_type="SA",
        lines=[
            JournalLineInput(account_code="1121", debit=Decimal("7")),
            JournalLineInput(account_code="511", credit=Decimal("7")),
        ],
        auto_post=True,
    )

    assert first_sa.document_number.endswith("SA-000001")
    assert first_kr.document_number.endswith("KR-000001")
    assert second_sa.document_number.endswith("SA-000002")


def test_posting_key_rejects_wrong_direction_and_account_type() -> None:
    conn = _conn()
    with pytest.raises(ValueError, match="requires CREDIT"):
        post_journal_entry(
            conn,
            entry_date=date.today(),
            reference="PK-DIRECTION",
            description="Wrong direction",
            created_by="system",
            lines=[
                JournalLineInput(account_code="642", debit=Decimal("10"), posting_key="50"),
                JournalLineInput(account_code="1121", credit=Decimal("10")),
            ],
            auto_post=True,
        )

    with pytest.raises(ValueError, match="cannot post account type EXPENSE"):
        post_journal_entry(
            conn,
            entry_date=date.today(),
            reference="PK-TYPE",
            description="Wrong account type",
            created_by="system",
            lines=[
                JournalLineInput(account_code="642", debit=Decimal("10"), posting_key="01"),
                JournalLineInput(account_code="1121", credit=Decimal("10")),
            ],
            auto_post=True,
        )


def test_parallel_ledger_trial_balance_filters_vas_and_ifrs() -> None:
    conn = _conn()
    post_journal_entry(
        conn,
        entry_date=date.today(),
        reference="VAS-001",
        description="VAS posting",
        created_by="system",
        lines=[
            JournalLineInput(account_code="1121", debit=Decimal("100")),
            JournalLineInput(account_code="511", credit=Decimal("100")),
        ],
        ledger_code="VAS",
        auto_post=True,
    )
    post_journal_entry(
        conn,
        entry_date=date.today(),
        reference="IFRS-001",
        description="IFRS adjustment",
        created_by="system",
        lines=[
            JournalLineInput(account_code="1121", debit=Decimal("25")),
            JournalLineInput(account_code="511", credit=Decimal("25")),
        ],
        ledger_code="IFRS",
        auto_post=True,
    )
    vas = get_trial_balance(conn, date.today(), ledger_code="VAS")
    ifrs = get_trial_balance(conn, date.today(), ledger_code="IFRS")
    assert vas.total_debit == Decimal("100.000000")
    assert ifrs.total_debit == Decimal("25.000000")


def test_ap_partial_and_full_clearing_updates_open_item() -> None:
    conn = _conn()
    bill = create_bill(
        conn,
        BillCreate(
            vendor_id="V001",
            vendor_name="Vendor 001",
            amount=Decimal("300"),
            currency="VND",
            due_date=date.today(),
            bill_ref="BILL-CLEAR-001",
            category="OFFICE",
        ),
        created_by="ap@psp.vn",
    )
    posted = approve_bill(conn, bill.id, "chief@psp.vn", approver_role="CFO")
    assert posted.status == "POSTED"
    partial = mark_bill_paid(conn, bill.id, "pay@psp.vn", amount=Decimal("100"), clearing_type="PARTIAL")
    assert partial.status == "PARTIAL"
    assert conn.execute("SELECT open_amount, status FROM subledger_open_items WHERE source_document_id = ?", [bill.id]).fetchone() == (Decimal("200.000000"), "PARTIAL")
    paid = mark_bill_paid(conn, bill.id, "pay@psp.vn", amount=Decimal("200"), clearing_type="FULL")
    assert paid.status == "PAID"
    assert conn.execute("SELECT open_amount, status FROM subledger_open_items WHERE source_document_id = ?", [bill.id]).fetchone() == (Decimal("0.000000"), "CLEARED")


def test_full_clearing_with_partial_amount_is_rejected_before_payment_journal() -> None:
    conn = _conn()
    bill = create_bill(
        conn,
        BillCreate(
            vendor_id="V001",
            vendor_name="Vendor 001",
            amount=Decimal("300"),
            currency="VND",
            due_date=date.today(),
            bill_ref="BILL-FULL-REJECT",
            category="OFFICE",
        ),
        created_by="ap@psp.vn",
    )
    approve_bill(conn, bill.id, "chief@psp.vn", approver_role="CFO")
    before_count = conn.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]

    with pytest.raises(HTTPException, match="FULL clearing requires full amount"):
        mark_bill_paid(conn, bill.id, "pay@psp.vn", amount=Decimal("100"), clearing_type="FULL")

    assert conn.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0] == before_count
    assert conn.execute("SELECT open_amount, status FROM subledger_open_items WHERE source_document_id = ?", [bill.id]).fetchone() == (Decimal("300.000000"), "OPEN")


def test_ar_credit_exposure_blocks_over_limit_and_receipt_reduces_exposure() -> None:
    conn = _conn()
    invoice = create_invoice(
        conn,
        InvoiceCreate(
            merchant_id="M001",
            amount=Decimal("600"),
            currency="VND",
            due_date=date.today(),
            description="Merchant fee",
        ),
    )
    assert credit_service.exposure(conn, "M001")["open_ar"] == Decimal("600.000000")
    with pytest.raises(HTTPException, match="exceeds credit limit"):
        create_invoice(
            conn,
            InvoiceCreate(
                merchant_id="M001",
                amount=Decimal("500"),
                currency="VND",
                due_date=date.today(),
                description="Over limit",
            ),
        )
    mark_paid(conn, invoice.id, "RCPT-001", "ar@psp.vn", amount=Decimal("600"), clearing_type="FULL")
    assert credit_service.exposure(conn, "M001")["open_ar"] == Decimal("0.000000")


def test_credit_block_release_persists_decision_audit() -> None:
    conn = _conn()
    blocked = credit_service.block(conn, party_id="M001", reviewer="cfo@psp.vn", reason="Manual risk review")
    assert blocked["credit_blocked"] is True
    with pytest.raises(HTTPException, match="credit blocked"):
        create_invoice(
            conn,
            InvoiceCreate(
                merchant_id="M001",
                amount=Decimal("10"),
                currency="VND",
                due_date=date.today(),
                description="Blocked merchant",
            ),
        )

    released = credit_service.release(conn, party_id="M001", reviewer="cfo@psp.vn", reason="Review completed")
    assert released["credit_blocked"] is False
    assert conn.execute("SELECT COUNT(*) FROM credit_decisions WHERE party_id = 'M001'").fetchone()[0] == 2
    invoice = create_invoice(
        conn,
        InvoiceCreate(
            merchant_id="M001",
            amount=Decimal("10"),
            currency="VND",
            due_date=date.today(),
            description="Released merchant",
        ),
    )
    assert invoice.status == "POSTED"


def test_legal_report_run_has_checksum_and_drilldown_document() -> None:
    conn = _conn()
    journal = post_journal_entry(
        conn,
        entry_date=date.today(),
        reference="LEGAL-001",
        description="Legal report document",
        created_by="system",
        lines=[
            JournalLineInput(account_code="1121", debit=Decimal("10")),
            JournalLineInput(account_code="511", credit=Decimal("10")),
        ],
        auto_post=True,
    )
    report = legal_report_service.generate_report(
        conn,
        report_type="B01-DN",
        period_from=date.today(),
        period_to=date.today(),
        ledger_code="VAS",
        generated_by="chief@psp.vn",
    )
    assert len(report["checksum"]) == 64
    assert report["rows"][0]["document_number"] == journal.document_number
    runs = legal_report_service.list_runs(conn, "B01-DN")
    assert runs[0]["checksum"] == report["checksum"]
