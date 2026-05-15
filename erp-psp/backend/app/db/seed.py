from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import duckdb
from passlib.context import CryptContext

from app.db.migrations import create_all_tables

password_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def seed_psp_data(conn: duckdb.DuckDBPyConnection) -> None:
    create_all_tables(conn)
    _seed_accounts(conn)
    _seed_users(conn)
    _seed_merchants(conn)
    _seed_fi_organization(conn)
    _seed_co_master_data(conn)
    _seed_tax_codes(conn)
    _seed_fiscal_periods(conn)
    _seed_approval_thresholds(conn)
    _seed_recon_tolerance(conn)
    _seed_blacklist_samples(conn)
    _seed_fx_rates(conn)

    # Analytics data: seed if either transactions OR journal_entries is empty
    txn_count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    je_count = conn.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
    if txn_count == 0 or je_count == 0:
        # Clean up any partial data from a previous failed seed
        if txn_count > 0 and je_count == 0:
            import logging
            logging.getLogger(__name__).info("Cleaning partial analytics data for re-seed...")
            for tbl in ["reconciliation_results", "bank_statements", "risk_scores",
                        "audit_trail", "transactions", "invoices", "bills"]:
                conn.execute(f"DELETE FROM {tbl}")  # noqa: S608
        try:
            from app.db.seed_analytics import seed_analytics  # noqa: PLC0415
            seed_analytics(conn)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("Analytics seed failed: %s", exc)


# ── ACCOUNTS ──────────────────────────────────────────────────────────────────

def _seed_accounts(conn: duckdb.DuckDBPyConnection) -> None:
    # (code, name, type, currency, parent, normal_balance)
    accounts = [
        ("1111", "Tiền mặt",                   "ASSET",     "VND",  None, "DEBIT"),
        ("1121", "VCB VND",                     "ASSET",     "VND",  None, "DEBIT"),
        ("1122", "Citibank USD",                "ASSET",     "USD",  None, "DEBIT"),
        ("1123", "Binance USDT",                "ASSET",     "USDT", None, "DEBIT"),
        ("1131", "E-wallet Clearing",           "ASSET",     "VND",  None, "DEBIT"),
        ("1281", "Payment Gateway Clearing",    "ASSET",     "VND",  None, "DEBIT"),
        ("131",  "Merchant Receivable",         "ASSET",     "VND",  None, "DEBIT"),
        ("1388", "Other Receivables",           "ASSET",     "VND",  None, "DEBIT"),
        ("2111", "Fixed Assets - Equipment",    "ASSET",     "VND",  None, "DEBIT"),
        ("2141", "Accumulated Depreciation",    "ASSET",     "VND",  None, "CREDIT"),
        ("331",  "Merchant Payable",            "LIABILITY", "VND",  None, "CREDIT"),
        ("3331", "VAT Payable",                 "LIABILITY", "VND",  None, "CREDIT"),
        ("3388", "Other Payables",              "LIABILITY", "VND",  None, "CREDIT"),
        ("411",  "Owner Equity",                "EQUITY",    "VND",  None, "CREDIT"),
        ("421",  "Retained Earnings",           "EQUITY",    "VND",  None, "CREDIT"),
        ("511",  "Transaction Fee Revenue",     "REVENUE",   "VND",  None, "CREDIT"),
        ("512",  "FX Revenue",                  "REVENUE",   "VND",  None, "CREDIT"),
        ("515",  "Interest Income",             "REVENUE",   "VND",  None, "CREDIT"),
        ("611",  "Acquiring Bank Fee",          "EXPENSE",   "VND",  None, "DEBIT"),
        ("612",  "Card Network Fee",            "EXPENSE",   "VND",  None, "DEBIT"),
        ("613",  "Bank Service Fee",            "EXPENSE",   "VND",  None, "DEBIT"),
        ("635",  "FX Loss",                     "EXPENSE",   "VND",  None, "DEBIT"),
        ("641",  "Marketing Cost",              "EXPENSE",   "VND",  None, "DEBIT"),
        ("642",  "Compliance Cost",             "EXPENSE",   "VND",  None, "DEBIT"),
        ("943",  "CO Allocation Clearing",      "EXPENSE",   "VND",  None, "CREDIT"),
        ("811",  "Fraud Loss",                  "EXPENSE",   "VND",  None, "DEBIT"),
        ("821",  "Chargeback Loss",             "EXPENSE",   "VND",  None, "DEBIT"),
        ("831",  "Unrealized FX Gain/Loss",     "EXPENSE",   "VND",  None, "DEBIT"),
    ]
    for code, name, account_type, currency, parent_id, normal_balance in accounts:
        conn.execute(
            """
            INSERT INTO accounts (id, code, name, account_type, currency, parent_id, normal_balance, is_active, created_at)
            SELECT ?, ?, ?, ?, ?, ?, ?, TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM accounts WHERE code = ?)
            """,
            [str(uuid4()), code, name, account_type, currency, parent_id, normal_balance, utcnow(), code],
        )


# ── USERS ─────────────────────────────────────────────────────────────────────

def _seed_users(conn: duckdb.DuckDBPyConnection) -> None:
    users = [
        ("admin@psp.vn",       "admin@psp.vn",       "ADMIN",             "Administrator"),
        ("finance@psp.vn",     "finance@psp.vn",     "FINANCE",           "Kế toán viên"),
        ("cfo@psp.vn",         "cfo@psp.vn",         "CFO",               "CFO"),
        ("chief@psp.vn",       "chief@psp.vn",       "CHIEF_ACCOUNTANT",  "Kế toán trưởng"),
        ("compliance@psp.vn",  "compliance@psp.vn",  "COMPLIANCE",        "Compliance Officer"),
        ("viewer@psp.vn",      "viewer@psp.vn",       "VIEWER",            "Viewer"),
    ]
    for email, password, role, full_name in users:
        hashed = password_context.hash(password)
        conn.execute(
            """
            INSERT INTO users (id, email, hashed_password, role, full_name, is_active, created_at)
            SELECT ?, ?, ?, ?, ?, TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM users WHERE email = ?)
            """,
            [str(uuid4()), email, hashed, role, full_name, utcnow(), email],
        )
        conn.execute(
            "UPDATE users SET hashed_password = ?, role = ?, full_name = ? WHERE email = ?",
            [hashed, role, full_name, email],
        )


# ── MERCHANTS ─────────────────────────────────────────────────────────────────

def _seed_merchants(conn: duckdb.DuckDBPyConnection) -> None:
    merchants = [
        ("MRC001", "Saigon Retail Hub",         "VCB",    "0123456789",    "VND",  "STANDARD"),
        ("MRC002", "Hanoi Digital Mart",         "CTB",    "9988776655",    "VND",  "STANDARD"),
        ("MRC003", "Da Nang Travel Pay",         "VCB",    "1029384756",    "VND",  "ELEVATED"),
        ("MRC004", "Mekong Game Studio",         "TCB",    "6677889900",    "VND",  "STANDARD"),
        ("MRC005", "Cross Border Crypto Shop",   "BINANCE","USDT-WALLET-001","USDT","HIGH"),
    ]
    for merchant in merchants:
        conn.execute(
            """
            INSERT INTO merchant_counterparties (id, merchant_code, name, settlement_bank, settlement_account, currency, risk_tier, created_at)
            SELECT ?, ?, ?, ?, ?, ?, ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM merchant_counterparties WHERE merchant_code = ?)
            """,
            [str(uuid4()), *merchant, utcnow(), merchant[0]],
        )


def _seed_fi_organization(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute(
        """
        INSERT INTO company_codes (code, name, country, currency, is_active, created_at)
        SELECT 'PSP_VN', 'Sentinel PSP Vietnam', 'VN', 'VND', TRUE, ?
        WHERE NOT EXISTS (SELECT 1 FROM company_codes WHERE code = 'PSP_VN')
        """,
        [utcnow()],
    )
    conn.execute(
        """
        INSERT INTO business_areas (code, name, company_code, is_active, created_at)
        SELECT 'PAYMENTS', 'Fintech Payments', 'PSP_VN', TRUE, ?
        WHERE NOT EXISTS (SELECT 1 FROM business_areas WHERE code = 'PAYMENTS')
        """,
        [utcnow()],
    )
    conn.execute(
        """
        INSERT INTO credit_control_areas (code, name, currency, credit_limit, exposure, is_active, created_at)
        SELECT 'PSP_CREDIT', 'PSP Merchant Credit Control', 'VND', 5000000000, 0, TRUE, ?
        WHERE NOT EXISTS (SELECT 1 FROM credit_control_areas WHERE code = 'PSP_CREDIT')
        """,
        [utcnow()],
    )
    conn.execute(
        """
        INSERT INTO customer_master (
            customer_id, name, company_code, credit_control_area,
            credit_limit, payment_terms_days, is_active, created_at
        )
        SELECT merchant_code, name, 'PSP_VN', 'PSP_CREDIT',
               1000000000, 30, TRUE, ?
        FROM merchant_counterparties m
        WHERE NOT EXISTS (
            SELECT 1 FROM customer_master c WHERE c.customer_id = m.merchant_code
        )
        """,
        [utcnow()],
    )
    vendors = [
        ("VND_BANK_FEE", "Vietnam Bank Fee Vendors", 15),
        ("CARD_NETWORK", "Card Network Vendors", 15),
        ("OPS_VENDOR", "Operations Vendors", 30),
        ("TECH_VENDOR", "Technology Vendors", 30),
    ]
    for vendor_id, name, terms in vendors:
        conn.execute(
            """
            INSERT INTO vendor_master (
                vendor_id, name, company_code, payment_terms_days, is_active, created_at
            )
            SELECT ?, ?, 'PSP_VN', ?, TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM vendor_master WHERE vendor_id = ?)
            """,
            [vendor_id, name, terms, utcnow(), vendor_id],
        )


# ── FISCAL PERIODS ────────────────────────────────────────────────────────────

def _seed_co_master_data(conn: duckdb.DuckDBPyConnection) -> None:
    cost_centers = [
        ("FIN", "Finance Operations", "finance@psp.vn"),
        ("RISK", "Risk & Compliance", "compliance@psp.vn"),
        ("TECH", "Platform Engineering", "admin@psp.vn"),
        ("OPS", "Payment Operations", "finance@psp.vn"),
    ]
    for code, name, owner in cost_centers:
        conn.execute(
            """
            INSERT INTO cost_centers (code, name, company_code, responsible_person, is_active, created_at)
            SELECT ?, ?, 'PSP_VN', ?, TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM cost_centers WHERE code = ?)
            """,
            [code, name, owner, utcnow(), code],
        )

    profit_centers = [
        ("PSP_FIAT", "Fiat Payment Profit Center", "PAYMENTS"),
        ("PSP_CRYPTO", "Crypto Settlement Profit Center", "CRYPTO"),
        ("PSP_RISK", "Risk Services Profit Center", "RISK"),
    ]
    for code, name, segment in profit_centers:
        conn.execute(
            """
            INSERT INTO profit_centers (code, name, company_code, segment, is_active, created_at)
            SELECT ?, ?, 'PSP_VN', ?, TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM profit_centers WHERE code = ?)
            """,
            [code, name, segment, utcnow(), code],
        )

    internal_orders = [
        ("AML-2026", "AML monitoring rollout", "RISK", "RELEASED"),
        ("ERP-CORE", "Financial accounting core", "FIN", "RELEASED"),
    ]
    for code, name, cost_center, order_status in internal_orders:
        conn.execute(
            """
            INSERT INTO internal_orders (code, name, company_code, cost_center_code, status, created_at)
            SELECT ?, ?, 'PSP_VN', ?, ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM internal_orders WHERE code = ?)
            """,
            [code, name, cost_center, order_status, utcnow(), code],
        )


def _seed_tax_codes(conn: duckdb.DuckDBPyConnection) -> None:
    tax_codes = [
        ("VAT0", "VAT 0%", "VAT_OUTPUT", 0, "3331", None),
        ("VAT5", "VAT 5%", "VAT_OUTPUT", 0.05, "3331", None),
        ("VAT10", "VAT 10%", "VAT_OUTPUT", 0.10, "3331", None),
        ("VATIN10", "Input VAT 10%", "VAT_INPUT", 0.10, None, "1388"),
        ("CIT20", "Corporate income tax 20%", "CIT", 0.20, "3331", None),
    ]
    for code, name, tax_type, rate, payable, receivable in tax_codes:
        conn.execute(
            """
            INSERT INTO tax_codes (
                code, name, tax_type, rate, payable_account_code,
                receivable_account_code, is_active, created_at
            )
            SELECT ?, ?, ?, ?, ?, ?, TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM tax_codes WHERE code = ?)
            """,
            [code, name, tax_type, rate, payable, receivable, utcnow(), code],
        )


def _seed_fiscal_periods(conn: duckdb.DuckDBPyConnection) -> None:
    periods = [
        ("2026-01", "2026-01-01", "2026-01-31", "LOCKED"),
        ("2026-02", "2026-02-01", "2026-02-28", "LOCKED"),
        ("2026-03", "2026-03-01", "2026-03-31", "LOCKED"),
        ("2026-04", "2026-04-01", "2026-04-30", "LOCKED"),
        ("2026-05", "2026-05-01", "2026-05-31", "OPEN"),
        ("2026-06", "2026-06-01", "2026-06-30", "OPEN"),
    ]
    for name, start, end, status in periods:
        conn.execute(
            """
            INSERT INTO fiscal_periods (id, period_name, start_date, end_date, status, created_at)
            SELECT ?, ?, ?, ?, ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM fiscal_periods WHERE period_name = ?)
            """,
            [str(uuid4()), name, start, end, status, utcnow(), name],
        )


# ── APPROVAL THRESHOLDS ───────────────────────────────────────────────────────

def _seed_approval_thresholds(conn: duckdb.DuckDBPyConnection) -> None:
    # VND thresholds (in đồng)
    thresholds = [
        # entity_type,          currency, auto_approve,    accountant,       chief_accountant,  cfo_above
        ("JOURNAL_ENTRY",       "VND",    0,               500_000_000,       2_000_000_000,     10_000_000_000),
        ("BILL_PAYMENT",        "VND",    10_000_000,      500_000_000,       2_000_000_000,     10_000_000_000),
        ("RECON_ADJUSTMENT",    "VND",    5_000_000,       100_000_000,       500_000_000,       2_000_000_000),
        ("JOURNAL_ENTRY",       "USD",    0,               20_000,            80_000,             400_000),
        ("BILL_PAYMENT",        "USD",    500,             20_000,            80_000,             400_000),
    ]
    for entity_type, currency, auto_approve, accountant, chief, cfo_above in thresholds:
        conn.execute(
            """
            INSERT INTO approval_thresholds (
                id, entity_type, currency,
                auto_approve_limit, accountant_limit,
                chief_accountant_limit, cfo_required_above,
                updated_by, updated_at
            )
            SELECT ?, ?, ?, ?, ?, ?, ?, 'system', ?
            WHERE NOT EXISTS (
                SELECT 1 FROM approval_thresholds WHERE entity_type = ? AND currency = ?
            )
            """,
            [str(uuid4()), entity_type, currency, auto_approve, accountant, chief, cfo_above, utcnow(), entity_type, currency],
        )


# ── RECONCILIATION TOLERANCE CONFIG ──────────────────────────────────────────

def _seed_recon_tolerance(conn: duckdb.DuckDBPyConnection) -> None:
    # bank_code, channel, currency, tolerance_pct (%), date_tolerance_days
    configs = [
        # Global default
        (None,       None,     None,   0.005, 3),
        # VCB — tighter tolerance, same-day settlement
        ("VCB",      None,     "VND",  0.003, 1),
        # Citibank USD — wider tolerance for FX rounding
        ("CTB",      None,     "USD",  0.010, 2),
        # Binance USDT — crypto, very tight tolerance, T+0
        ("BINANCE",  "CRYPTO", "USDT", 0.001, 0),
        # E-wallet channel
        (None,       "EWALLET","VND",  0.005, 1),
    ]
    for bank_code, channel, currency, tol_pct, date_days in configs:
        conn.execute(
            """
            INSERT INTO recon_tolerance_config (id, bank_code, channel, currency, tolerance_pct, date_tolerance_days, updated_by, updated_at)
            SELECT ?, ?, ?, ?, ?, ?, 'system', ?
            WHERE NOT EXISTS (
                SELECT 1 FROM recon_tolerance_config
                WHERE (bank_code IS NOT DISTINCT FROM ?)
                  AND (channel IS NOT DISTINCT FROM ?)
                  AND (currency IS NOT DISTINCT FROM ?)
            )
            """,
            [str(uuid4()), bank_code, channel, currency, tol_pct, date_days, utcnow(), bank_code, channel, currency],
        )


# ── BLACKLIST SAMPLE ENTRIES ──────────────────────────────────────────────────

def _seed_blacklist_samples(conn: duckdb.DuckDBPyConnection) -> None:
    entries = [
        ("COUNTERPARTY_ACCOUNT", "9999888877776666", "INTERNAL_BLACKLIST", "Known fraud account",            "CRITICAL"),
        ("COUNTERPARTY_ACCOUNT", "1234567890123456", "INTERNAL_BLACKLIST", "Reported by compliance team",    "HIGH"),
        ("MERCHANT_CODE",        "MRC_SUSPENDED_01", "INTERNAL_BLACKLIST", "Suspended for AML violation",    "CRITICAL"),
        ("COUNTRY",              "KP",               "UN_SANCTIONS",       "North Korea — UNSC sanctions",   "CRITICAL"),
        ("COUNTRY",              "IR",               "OFAC",               "Iran — OFAC sanctions",          "CRITICAL"),
        ("NAME_FUZZY",           "SHELL CORP",       "SBV_WATCHLIST",      "Shell company pattern",          "MEDIUM"),
    ]
    for entry_type, value, list_name, reason, severity in entries:
        conn.execute(
            """
            INSERT INTO blacklist_entries (id, entry_type, value, list_name, reason, severity, is_active, added_by, added_at)
            SELECT ?, ?, ?, ?, ?, ?, TRUE, 'system', ?
            WHERE NOT EXISTS (
                SELECT 1 FROM blacklist_entries WHERE value = ? AND list_name = ?
            )
            """,
            [str(uuid4()), entry_type, value, list_name, reason, severity, utcnow(), value, list_name],
        )


# ── FX RATES (sample) ─────────────────────────────────────────────────────────

def _seed_fx_rates(conn: duckdb.DuckDBPyConnection) -> None:
    rates = [
        ("2026-05-09", "USD",  "VND",  25_450.0,  "SBV"),
        ("2026-05-09", "USDT", "VND",  25_400.0,  "MANUAL"),
        ("2026-05-09", "EUR",  "VND",  27_200.0,  "ECB"),
        ("2026-05-08", "USD",  "VND",  25_430.0,  "SBV"),
        ("2026-05-07", "USD",  "VND",  25_410.0,  "SBV"),
    ]
    for rate_date, from_ccy, to_ccy, rate, source in rates:
        conn.execute(
            """
            INSERT INTO fx_rates (id, rate_date, from_currency, to_currency, rate, source, created_at)
            SELECT ?, ?, ?, ?, ?, ?, ?
            WHERE NOT EXISTS (
                SELECT 1 FROM fx_rates
                WHERE rate_date = ? AND from_currency = ? AND to_currency = ? AND source = ?
            )
            """,
            [str(uuid4()), rate_date, from_ccy, to_ccy, rate, source, utcnow(), rate_date, from_ccy, to_ccy, source],
        )
