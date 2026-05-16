from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import duckdb

from app.services import audit_service
from app.services.ledger_service import JournalLineInput, post_journal_entry


def list_master_data(conn: duckdb.DuckDBPyConnection, table_name: str) -> list[dict]:
    allowed_tables = {
        "company_codes",
        "business_areas",
        "credit_control_areas",
        "customer_master",
        "vendor_master",
        "accounts",
        "cost_centers",
        "profit_centers",
        "internal_orders",
        "tax_codes",
        "fixed_assets",
    }
    if table_name not in allowed_tables:
        raise ValueError(f"Unsupported master-data table: {table_name}")

    rows = conn.execute(f"SELECT * FROM {table_name}").fetchall()  # noqa: S608
    columns = [desc[0] for desc in conn.description]
    return [dict(zip(columns, row, strict=False)) for row in rows]


def create_fixed_asset(
    conn: duckdb.DuckDBPyConnection,
    *,
    asset_code: str,
    name: str,
    acquisition_date: date,
    original_cost: Decimal,
    useful_life_months: int,
    created_by: str,
    currency: str = "VND",
    company_code: str = "PSP_VN",
    business_area: str = "PAYMENTS",
    cost_center_code: str | None = None,
) -> dict:
    if original_cost <= 0:
        raise ValueError("original_cost must be greater than 0")
    if useful_life_months <= 0:
        raise ValueError("useful_life_months must be greater than 0")
    _ensure_code_exists(conn, "company_codes", "code", company_code)
    _ensure_code_exists(conn, "business_areas", "code", business_area)
    if cost_center_code:
        _ensure_code_exists(conn, "cost_centers", "code", cost_center_code)

    asset_id = uuid4()
    now = datetime.now(timezone.utc)
    conn.execute(
        """
        INSERT INTO fixed_assets (
            id, asset_code, name, company_code, business_area, cost_center_code,
            acquisition_date, capitalization_date, original_cost, currency,
            useful_life_months, status, created_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?)
        """,
        [
            asset_id,
            asset_code,
            name,
            company_code,
            business_area,
            cost_center_code,
            acquisition_date,
            acquisition_date,
            original_cost,
            currency,
            useful_life_months,
            created_by,
            now,
        ],
    )
    audit_service.log(
        conn,
        entity_type="fixed_asset",
        entity_id=asset_id,
        action="CREATE",
        performed_by=created_by,
        new_value=f"{asset_code}:{original_cost} {currency}",
    )
    return get_fixed_asset(conn, asset_id)


def get_fixed_asset(conn: duckdb.DuckDBPyConnection, asset_id: UUID | str) -> dict:
    row = conn.execute("SELECT * FROM fixed_assets WHERE id = ?", [str(asset_id)]).fetchone()
    if row is None:
        raise ValueError(f"Fixed asset not found: {asset_id}")
    columns = [desc[0] for desc in conn.description]
    return dict(zip(columns, row, strict=False))


def run_fixed_asset_depreciation(
    conn: duckdb.DuckDBPyConnection,
    *,
    period_name: str,
    run_by: str,
) -> dict:
    period = conn.execute(
        "SELECT start_date, end_date, status FROM fiscal_periods WHERE period_name = ?",
        [period_name],
    ).fetchone()
    if period is None:
        raise ValueError(f"Fiscal period not found: {period_name}")
    if period[2] == "LOCKED":
        raise ValueError(f"Fiscal period is locked: {period_name}")

    rows = conn.execute(
        """
        SELECT id, asset_code, name, original_cost, accumulated_depreciation,
               useful_life_months, currency, depreciation_expense_account_code,
               accumulated_depr_account_code
        FROM fixed_assets
        WHERE status = 'ACTIVE'
          AND capitalization_date <= ?
          AND NOT EXISTS (
              SELECT 1 FROM fixed_asset_depreciation_runs r
              WHERE r.asset_id = fixed_assets.id AND r.period_name = ?
          )
        ORDER BY asset_code
        """,
        [period[1], period_name],
    ).fetchall()

    posted = []
    for row in rows:
        (
            asset_id,
            asset_code,
            name,
            original_cost,
            accumulated,
            useful_life_months,
            currency,
            expense_account,
            accum_account,
        ) = row
        monthly = (Decimal(str(original_cost)) / Decimal(str(useful_life_months))).quantize(Decimal("0.01"))
        remaining = Decimal(str(original_cost)) - Decimal(str(accumulated))
        amount = min(monthly, remaining)
        if amount <= 0:
            continue

        journal = post_journal_entry(
            conn,
            entry_date=period[1],
            reference=f"DEP-{period_name}-{asset_code}",
            description=f"Fixed asset depreciation {asset_code} - {name}",
            created_by="system",
            lines=[
                JournalLineInput(account_code=expense_account, debit=amount, memo=f"Depreciation {asset_code}"),
                JournalLineInput(account_code=accum_account, credit=amount, memo=f"Accumulated depreciation {asset_code}"),
            ],
            currency=currency,
            auto_post=True,
        )
        run_id = uuid4()
        conn.execute(
            """
            INSERT INTO fixed_asset_depreciation_runs (
                id, asset_id, period_name, depreciation_amount, currency,
                journal_entry_id, run_by, run_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [run_id, asset_id, period_name, amount, currency, journal.id, run_by, datetime.now(timezone.utc)],
        )
        conn.execute(
            """
            UPDATE fixed_assets
            SET accumulated_depreciation = accumulated_depreciation + ?
            WHERE id = ?
            """,
            [amount, asset_id],
        )
        audit_service.log(
            conn,
            entity_type="fixed_asset",
            entity_id=asset_id,
            action="UPDATE",
            performed_by=run_by,
            field_name="accumulated_depreciation",
            new_value=str(amount),
            reason=f"Depreciation run {period_name}",
        )
        posted.append({"asset_code": asset_code, "amount": amount, "journal_entry_id": str(journal.id)})

    return {"period_name": period_name, "posted_count": len(posted), "posted": posted}


def create_tax_document(
    conn: duckdb.DuckDBPyConnection,
    *,
    document_ref: str,
    tax_code: str,
    taxable_amount: Decimal,
    source_document_type: str,
    created_by: str,
    source_document_id: UUID | str | None = None,
    currency: str = "VND",
) -> dict:
    if taxable_amount <= 0:
        raise ValueError("taxable_amount must be greater than 0")
    tax = conn.execute(
        """
        SELECT tax_type, rate, payable_account_code, receivable_account_code
        FROM tax_codes
        WHERE code = ? AND is_active = TRUE
        """,
        [tax_code],
    ).fetchone()
    if tax is None:
        raise ValueError(f"Active tax code not found: {tax_code}")

    tax_type, rate, payable_account, receivable_account = tax
    tax_amount = (taxable_amount * Decimal(str(rate))).quantize(Decimal("0.01"))
    if tax_amount <= 0:
        raise ValueError("tax_amount is zero; use VAT0 as reporting-only tax code without posting")

    if tax_type == "VAT_INPUT":
        debit_account = receivable_account or "1388"
        credit_account = "331"
    else:
        debit_account = "131"
        credit_account = payable_account or "3331"

    journal = post_journal_entry(
        conn,
        entry_date=date.today(),
        reference=f"TAX-{document_ref}",
        description=f"Tax posting {tax_code} for {document_ref}",
        created_by="system",
        lines=[
            JournalLineInput(account_code=debit_account, debit=tax_amount, memo=f"{tax_code} debit"),
            JournalLineInput(account_code=credit_account, credit=tax_amount, memo=f"{tax_code} credit"),
        ],
        currency=currency,
        auto_post=True,
    )
    document_id = uuid4()
    conn.execute(
        """
        INSERT INTO tax_documents (
            id, document_ref, source_document_type, source_document_id, tax_code,
            taxable_amount, tax_amount, currency, status, journal_entry_id,
            created_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'POSTED', ?, ?, ?)
        """,
        [
            document_id,
            document_ref,
            source_document_type,
            str(source_document_id) if source_document_id else None,
            tax_code,
            taxable_amount,
            tax_amount,
            currency,
            journal.id,
            created_by,
            datetime.now(timezone.utc),
        ],
    )
    audit_service.log(
        conn,
        entity_type="tax_document",
        entity_id=document_id,
        action="CREATE",
        performed_by=created_by,
        new_value=f"{document_ref}:{tax_code}:{tax_amount} {currency}",
    )
    return {
        "id": str(document_id),
        "document_ref": document_ref,
        "tax_code": tax_code,
        "taxable_amount": taxable_amount,
        "tax_amount": tax_amount,
        "currency": currency,
        "status": "POSTED",
        "journal_entry_id": str(journal.id),
    }


def create_cost_allocation_rule(
    conn: duckdb.DuckDBPyConnection,
    *,
    rule_code: str,
    name: str,
    sender_cost_center: str,
    receiver_cost_center: str,
    allocation_basis: str,
    allocation_value: Decimal,
    created_by: str,
    cost_element_account_code: str = "642",
    secondary_cost_element_code: str = "943",
    cycle_type: str = "DISTRIBUTION",
) -> dict:
    """Tạo cost allocation rule.

    cycle_type:
      - DISTRIBUTION: phân bổ giữ identity của primary cost element. Sender CC
        DR primary CE → giảm, receiver CC CR primary CE → tăng (qua secondary CE).
      - ASSESSMENT: gom toàn bộ chi phí primary CE ở sender → 1 secondary CE
        duy nhất ở receiver. Mất identity primary CE.
    """
    if allocation_value <= 0:
        raise ValueError("allocation_value must be greater than 0")
    cycle_type = cycle_type.upper()
    if cycle_type not in ("DISTRIBUTION", "ASSESSMENT"):
        raise ValueError("cycle_type phải là DISTRIBUTION hoặc ASSESSMENT")
    _ensure_code_exists(conn, "cost_centers", "code", sender_cost_center)
    _ensure_code_exists(conn, "cost_centers", "code", receiver_cost_center)
    _ensure_account_code(conn, cost_element_account_code)
    _ensure_account_code(conn, secondary_cost_element_code)

    rule_id = uuid4()
    conn.execute(
        """
        INSERT INTO cost_allocation_rules (
            id, rule_code, name, sender_cost_center, receiver_cost_center,
            allocation_basis, allocation_value, cost_element_account_code,
            secondary_cost_element_code, cycle_type, created_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            rule_id,
            rule_code,
            name,
            sender_cost_center,
            receiver_cost_center,
            allocation_basis,
            allocation_value,
            cost_element_account_code,
            secondary_cost_element_code,
            cycle_type,
            created_by,
            datetime.now(timezone.utc),
        ],
    )
    audit_service.log(
        conn,
        entity_type="cost_allocation_rule",
        entity_id=rule_id,
        action="CREATE",
        performed_by=created_by,
        new_value=rule_code,
    )
    return get_cost_allocation_rule(conn, rule_id)


def get_cost_allocation_rule(conn: duckdb.DuckDBPyConnection, rule_id: UUID | str) -> dict:
    row = conn.execute("SELECT * FROM cost_allocation_rules WHERE id = ?", [str(rule_id)]).fetchone()
    if row is None:
        raise ValueError(f"Cost allocation rule not found: {rule_id}")
    columns = [desc[0] for desc in conn.description]
    return dict(zip(columns, row, strict=False))


def run_cost_allocation(
    conn: duckdb.DuckDBPyConnection,
    *,
    rule_code: str,
    period_name: str,
    base_amount: Decimal,
    run_by: str,
    currency: str = "VND",
) -> dict:
    if base_amount <= 0:
        raise ValueError("base_amount must be greater than 0")
    period = conn.execute(
        "SELECT end_date, status FROM fiscal_periods WHERE period_name = ?",
        [period_name],
    ).fetchone()
    if period is None:
        raise ValueError(f"Fiscal period not found: {period_name}")
    if period[1] == "LOCKED":
        raise ValueError(f"Fiscal period is locked: {period_name}")

    rule = conn.execute(
        """
        SELECT id, rule_code, name, sender_cost_center, receiver_cost_center,
               allocation_basis, allocation_value, secondary_cost_element_code,
               cost_element_account_code, cycle_type
        FROM cost_allocation_rules
        WHERE rule_code = ? AND is_active = TRUE
        """,
        [rule_code],
    ).fetchone()
    if rule is None:
        raise ValueError(f"Active allocation rule not found: {rule_code}")

    rule_id, _, name, sender, receiver, basis, value, secondary_account, primary_account, cycle_type = rule
    cycle_type = (cycle_type or "DISTRIBUTION").upper()
    duplicate = conn.execute(
        "SELECT id FROM cost_allocation_runs WHERE rule_id = ? AND period_name = ?",
        [rule_id, period_name],
    ).fetchone()
    if duplicate:
        raise ValueError(f"Allocation rule {rule_code} already ran for {period_name}")

    amount = base_amount if basis == "MANUAL_AMOUNT" else (base_amount * Decimal(str(value)) / Decimal("100")).quantize(Decimal("0.01"))

    # ── Journal entry differs by cycle type ──────────────────────────────────
    # DISTRIBUTION: primary CE chuyển từ sender→receiver, giữ identity của CE.
    #   DR primary @receiver / CR primary @sender
    # ASSESSMENT: gộp primary CEs vào 1 secondary CE.
    #   DR secondary @receiver / CR secondary @sender (primary CE mất identity)
    if cycle_type == "ASSESSMENT":
        ref_prefix = "CO-ASMT"
        je_account_dr = secondary_account
        je_account_cr = secondary_account
        memo_dr = f"Receiver CC {receiver} (secondary CE)"
        memo_cr = f"Sender CC {sender} (secondary CE)"
    else:  # DISTRIBUTION
        ref_prefix = "CO-DIST"
        je_account_dr = primary_account
        je_account_cr = primary_account
        memo_dr = f"Receiver CC {receiver} (primary CE {primary_account})"
        memo_cr = f"Sender CC {sender} (primary CE {primary_account})"

    journal = post_journal_entry(
        conn,
        entry_date=period[0],
        reference=f"{ref_prefix}-{period_name}-{rule_code}",
        description=f"{cycle_type} {name}: {sender} -> {receiver}",
        created_by="system",
        lines=[
            JournalLineInput(account_code=je_account_dr, debit=amount, memo=memo_dr),
            JournalLineInput(account_code=je_account_cr, credit=amount, memo=memo_cr),
        ],
        currency=currency,
        auto_post=True,
    )
    run_id = uuid4()
    conn.execute(
        """
        INSERT INTO cost_allocation_runs (
            id, rule_id, period_name, allocated_amount, currency,
            journal_entry_id, status, run_by, run_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'POSTED', ?, ?)
        """,
        [run_id, rule_id, period_name, amount, currency, journal.id, run_by, datetime.now(timezone.utc)],
    )
    audit_service.log(
        conn,
        entity_type="cost_allocation_run",
        entity_id=run_id,
        action="CREATE",
        performed_by=run_by,
        new_value=f"{rule_code}:{amount} {currency}",
    )
    return {
        "run_id": str(run_id),
        "rule_code": rule_code,
        "period_name": period_name,
        "allocated_amount": amount,
        "journal_entry_id": str(journal.id),
        "cycle_type": cycle_type,
        "status": "POSTED",
    }


def _ensure_code_exists(conn: duckdb.DuckDBPyConnection, table_name: str, column_name: str, value: str) -> None:
    row = conn.execute(
        f"SELECT 1 FROM {table_name} WHERE {column_name} = ? LIMIT 1",  # noqa: S608
        [value],
    ).fetchone()
    if row is None:
        raise ValueError(f"{table_name}.{column_name} not found: {value}")


def _ensure_account_code(conn: duckdb.DuckDBPyConnection, code: str) -> None:
    _ensure_code_exists(conn, "accounts", "code", code)
