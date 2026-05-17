from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import duckdb
from passlib.context import CryptContext

from app.db.migrations import create_all_tables

password_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def seed_master_data(conn: duckdb.DuckDBPyConnection) -> None:
    create_all_tables(conn)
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


def seed_demo_analytics(
    conn: duckdb.DuckDBPyConnection,
    *,
    seed_analytics_data: bool = False,
    seed_demo_documents: bool = False,
) -> None:
    include_transactions = seed_analytics_data and _table_count(conn, "transactions") == 0
    include_documents = seed_demo_documents and all(
        _table_count(conn, table) == 0 for table in ("invoices", "bills", "journal_entries")
    )
    if not include_transactions and not include_documents:
        return

    try:
        from app.db.seed_analytics import seed_analytics  # noqa: PLC0415

        seed_analytics(
            conn,
            include_transactions=include_transactions,
            include_documents=include_documents,
        )
    except Exception as exc:
        import logging

        logging.getLogger(__name__).warning("Demo analytics seed failed: %s", exc)


def seed_psp_data(
    conn: duckdb.DuckDBPyConnection,
    *,
    seed_master_data_enabled: bool = True,
    seed_analytics_data: bool = False,
    seed_demo_documents: bool = False,
) -> None:
    if seed_master_data_enabled:
        seed_master_data(conn)
    else:
        create_all_tables(conn)

    seed_demo_analytics(
        conn,
        seed_analytics_data=seed_analytics_data,
        seed_demo_documents=seed_demo_documents,
    )


def _table_count(conn: duckdb.DuckDBPyConnection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] or 0)  # noqa: S608


# ── ACCOUNTS ──────────────────────────────────────────────────────────────────

def _seed_accounts(conn: duckdb.DuckDBPyConnection) -> None:
    # (code, name, type, currency, parent, normal_balance, cash_flow_section)
    # cash_flow_section: OPERATING | INVESTING | FINANCING | NONE
    accounts = [
        # ── CASH & CASH EQUIVALENTS — section field NONE vì chính nó là tiền
        ("1111", "Tiền mặt",                   "ASSET",     "VND",  None, "DEBIT",  "NONE"),
        ("1121", "VCB VND",                     "ASSET",     "VND",  None, "DEBIT",  "NONE"),
        ("1122", "Citibank USD",                "ASSET",     "USD",  None, "DEBIT",  "NONE"),
        ("1123", "Binance USDT",                "ASSET",     "USDT", None, "DEBIT",  "NONE"),
        ("1131", "E-wallet Clearing",           "ASSET",     "VND",  None, "DEBIT",  "NONE"),
        ("1281", "Payment Gateway Clearing",    "ASSET",     "VND",  None, "DEBIT",  "NONE"),

        # ── RECEIVABLES (trade) → Operating
        ("131",  "Merchant Receivable",         "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),
        ("1388", "Other Receivables",           "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),

        # ── FIXED ASSETS & INVESTMENTS → Investing
        ("2111", "Fixed Assets - Equipment",    "ASSET",     "VND",  None, "DEBIT",  "INVESTING"),
        ("2141", "Accumulated Depreciation",    "ASSET",     "VND",  None, "CREDIT", "INVESTING"),
        ("121",  "Short-term Investments",      "ASSET",     "VND",  None, "DEBIT",  "INVESTING"),
        ("221",  "Long-term Investments",       "ASSET",     "VND",  None, "DEBIT",  "INVESTING"),
        ("228",  "Other Investments",           "ASSET",     "VND",  None, "DEBIT",  "INVESTING"),

        # ── PAYABLES (trade) → Operating
        ("331",  "Merchant Payable",            "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),
        ("3331", "VAT Payable",                 "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),
        ("3388", "Other Payables",              "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),

        # ── LOANS & DEBT → Financing
        ("311",  "Short-term Loans",            "LIABILITY", "VND",  None, "CREDIT", "FINANCING"),
        ("341",  "Long-term Loans",             "LIABILITY", "VND",  None, "CREDIT", "FINANCING"),

        # ── EQUITY → Financing
        ("411",  "Owner Equity",                "EQUITY",    "VND",  None, "CREDIT", "FINANCING"),
        ("421",  "Retained Earnings",           "EQUITY",    "VND",  None, "CREDIT", "FINANCING"),

        # ── REVENUE → Operating
        ("511",  "Transaction Fee Revenue",     "REVENUE",   "VND",  None, "CREDIT", "OPERATING"),
        ("512",  "FX Revenue",                  "REVENUE",   "VND",  None, "CREDIT", "OPERATING"),
        ("515",  "Interest Income",             "REVENUE",   "VND",  None, "CREDIT", "OPERATING"),

        # ── EXPENSE → Operating (trừ depreciation cost — phi cash flow)
        ("611",  "Acquiring Bank Fee",          "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("612",  "Card Network Fee",            "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("613",  "Bank Service Fee",            "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("635",  "FX Loss",                     "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("641",  "Marketing Cost",              "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("642",  "Compliance Cost",             "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("943",  "CO Allocation Clearing",      "EXPENSE",   "VND",  None, "CREDIT", "NONE"),
        ("811",  "Fraud Loss",                  "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("821",  "Chargeback Loss",             "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("831",  "Unrealized FX Gain/Loss",     "EXPENSE",   "VND",  None, "DEBIT",  "NONE"),

        # ─── Vietnam VAS QĐ 200/2014/TT-BTC — extended chart of accounts ───
        # Nhóm 1 - Tài sản ngắn hạn (Current Assets)
        ("112",  "Tiền gửi ngân hàng (tổng hợp)","ASSET",     "VND",  None, "DEBIT",  "NONE"),
        ("128",  "Đầu tư nắm giữ đến đáo hạn",   "ASSET",     "VND",  None, "DEBIT",  "INVESTING"),
        ("133",  "Thuế GTGT được khấu trừ",      "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),
        ("136",  "Phải thu nội bộ",              "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),
        ("141",  "Tạm ứng",                      "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),
        ("151",  "Hàng mua đang đi đường",       "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),
        ("152",  "Nguyên liệu, vật liệu",        "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),
        ("153",  "Công cụ, dụng cụ",             "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),
        ("154",  "Chi phí SXKD dở dang",         "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),
        ("155",  "Thành phẩm",                   "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),
        ("156",  "Hàng hóa",                     "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),

        # Nhóm 2 - Tài sản dài hạn (Non-current Assets)
        ("213",  "TSCĐ vô hình",                 "ASSET",     "VND",  None, "DEBIT",  "INVESTING"),
        ("214",  "Hao mòn TSCĐ vô hình",         "ASSET",     "VND",  None, "CREDIT", "INVESTING"),
        ("222",  "Đầu tư vào CT liên doanh, LK", "ASSET",     "VND",  None, "DEBIT",  "INVESTING"),
        ("242",  "Chi phí trả trước",            "ASSET",     "VND",  None, "DEBIT",  "OPERATING"),

        # Nhóm 3 - Nợ phải trả (Liabilities) — extension
        ("333",  "Thuế và các khoản phải nộp NN","LIABILITY", "VND",  None, "CREDIT", "OPERATING"),
        ("3333", "Thuế xuất, nhập khẩu",         "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),
        ("3334", "Thuế TNDN phải nộp",           "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),
        ("3335", "Thuế TNCN phải nộp",           "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),
        ("334",  "Phải trả người lao động",      "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),
        ("335",  "Chi phí phải trả",             "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),
        ("336",  "Phải trả nội bộ",              "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),
        ("338",  "Phải trả khác",                "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),
        ("343",  "Trái phiếu phát hành",         "LIABILITY", "VND",  None, "CREDIT", "FINANCING"),
        ("352",  "Dự phòng phải trả",            "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),
        ("353",  "Quỹ khen thưởng, phúc lợi",    "LIABILITY", "VND",  None, "CREDIT", "OPERATING"),

        # Nhóm 4 - Vốn chủ sở hữu (Equity) — extension
        ("412",  "Chênh lệch đánh giá lại tài sản","EQUITY",   "VND",  None, "CREDIT", "FINANCING"),
        ("413",  "Chênh lệch tỷ giá hối đoái",   "EQUITY",    "VND",  None, "CREDIT", "FINANCING"),
        ("414",  "Quỹ đầu tư phát triển",        "EQUITY",    "VND",  None, "CREDIT", "FINANCING"),
        ("418",  "Các quỹ thuộc VCSH",           "EQUITY",    "VND",  None, "CREDIT", "FINANCING"),
        ("419",  "Cổ phiếu quỹ",                 "EQUITY",    "VND",  None, "DEBIT",  "FINANCING"),

        # Nhóm 5 - Doanh thu (Revenue) — extension
        ("521",  "Các khoản giảm trừ doanh thu", "REVENUE",   "VND",  None, "DEBIT",  "OPERATING"),

        # Nhóm 6 - Chi phí SXKD (Cost of Production) — extension
        ("621",  "Chi phí NVL trực tiếp",        "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("622",  "Chi phí nhân công trực tiếp",  "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("627",  "Chi phí sản xuất chung",       "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("632",  "Giá vốn hàng bán",             "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),

        # Nhóm 7 - Thu nhập khác (Other Revenue)
        ("711",  "Thu nhập khác",                "REVENUE",   "VND",  None, "CREDIT", "OPERATING"),

        # Nhóm 8 - Chi phí thuế TNDN
        ("8211", "Chi phí thuế TNDN hiện hành",  "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),
        ("8212", "Chi phí thuế TNDN hoãn lại",   "EXPENSE",   "VND",  None, "DEBIT",  "OPERATING"),

        # Nhóm 9 - Xác định kết quả kinh doanh
        ("911",  "Xác định kết quả kinh doanh",  "EQUITY",    "VND",  None, "CREDIT", "NONE"),
    ]
    for code, name, account_type, currency, parent_id, normal_balance, cash_flow_section in accounts:
        conn.execute(
            """
            INSERT INTO accounts (id, code, name, account_type, currency, parent_id, normal_balance, cash_flow_section, is_active, created_at)
            SELECT ?, ?, ?, ?, ?, ?, ?, ?, TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM accounts WHERE code = ?)
            """,
            [str(uuid4()), code, name, account_type, currency, parent_id, normal_balance, cash_flow_section, utcnow(), code],
        )
        # Backfill cash_flow_section for existing rows (idempotent)
        conn.execute(
            "UPDATE accounts SET cash_flow_section = ? WHERE code = ? AND (cash_flow_section IS NULL OR cash_flow_section = '')",
            [cash_flow_section, code],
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
    # Client layer (SAP top of hierarchy)
    clients = [
        ("CLIENT_PSP",  "IFRMARS PSP Group (Production)", "VN", True),
        ("CLIENT_DEMO", "Demo/Training Client",            "VN", False),
        ("CLIENT_QAS",  "Quality Assurance Client",        "VN", False),
    ]
    for code, name, country, is_prod in clients:
        conn.execute(
            """
            INSERT INTO clients (code, name, country, is_production, is_active, created_at)
            SELECT ?, ?, ?, ?, TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM clients WHERE code = ?)
            """,
            [code, name, country, is_prod, utcnow(), code],
        )

    # Multiple Company Codes for international consolidation testing (all under CLIENT_PSP)
    companies = [
        ("PSP_VN", "IFRMARS PSP Vietnam",  "VN", "VND"),
        ("PSP_SG", "IFRMARS PSP Singapore","SG", "SGD"),
        ("PSP_TH", "IFRMARS PSP Thailand", "TH", "THB"),
    ]
    for code, name, country, currency in companies:
        conn.execute(
            """
            INSERT INTO company_codes (code, name, country, currency, client_code, is_active, created_at)
            SELECT ?, ?, ?, ?, 'CLIENT_PSP', TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM company_codes WHERE code = ?)
            """,
            [code, name, country, currency, utcnow(), code],
        )
    # Backfill existing rows
    conn.execute("UPDATE company_codes SET client_code = 'CLIENT_PSP' WHERE client_code IS NULL")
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
        # Individual vendors thường dùng trong test & demo
        ("V001",   "Test Vendor V001", 30),
        ("VND001", "Test Vendor Co", 30),
        ("VEN001", "Generic Vendor 001", 30),
        ("VCB_FEES", "Vietcombank - PSP Fees Account", 15),
        ("VISA_NETWORK", "Visa International", 30),
        ("MASTERCARD_NETWORK", "Mastercard International", 30),
        ("AWS_INFRA", "Amazon Web Services Vietnam", 30),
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

def _seed_ai_engine_config(conn: duckdb.DuckDBPyConnection) -> None:
    """Seed risk thresholds (SSOT) + initial production model registry."""
    thresholds = [
        ("MEDIUM",   0.85, "Recommended threshold for MEDIUM risk classification"),
        ("HIGH",     0.95, "Recommended threshold for HIGH risk + alert publish"),
        ("CRITICAL", 0.99, "Recommended threshold for CRITICAL risk classification"),
        ("LOW",      0.30, "Below this score = automatically NORMAL/LOW"),
    ]
    for name, threshold, description in thresholds:
        conn.execute(
            """
            INSERT INTO risk_thresholds (name, threshold, description, updated_by, updated_at)
            SELECT ?, ?, ?, 'system', ?
            WHERE NOT EXISTS (SELECT 1 FROM risk_thresholds WHERE name = ?)
            """,
            [name, threshold, description, utcnow(), name],
        )

    # Initial production model in registry
    conn.execute(
        """
        INSERT INTO ml_model_registry
            (version, model_dir, status, canary_traffic_pct, auc, f1,
             promoted_by, promoted_at, notes, created_at)
        SELECT 'v4_20m_2026_05', 'ai-engine/models/20m', 'PRODUCTION', 100,
               0.9908, 0.5297, 'system', ?,
               'V4 ensemble: CatBoost + HistGB + ExtraTrees + IF + LR meta. AUC 0.9908 on IBM AMLSim test.',
               ?
        WHERE NOT EXISTS (SELECT 1 FROM ml_model_registry WHERE version = 'v4_20m_2026_05')
        """,
        [utcnow(), utcnow()],
    )


def _seed_fiscal_year_variants(conn: duckdb.DuckDBPyConnection) -> None:
    """Seed SAP fiscal year variants. K4 (calendar) là default cho VN."""
    variants = [
        ("K4", "Calendar Year (Jan-Dec)",       1,  12, False),
        ("V3", "Fiscal Year Apr-Mar (Japan)",   4,  12, False),
        ("V6", "Fiscal Year Jul-Jun (Australia)",7, 12, False),
        ("V9", "Fiscal Year Oct-Sep (US Fed)", 10,  12, False),
    ]
    for code, name, sm, np, sp in variants:
        conn.execute(
            """
            INSERT INTO fiscal_year_variants (code, name, start_month, number_of_periods, has_special_periods, created_at)
            SELECT ?, ?, ?, ?, ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM fiscal_year_variants WHERE code = ?)
            """,
            [code, name, sm, np, sp, utcnow(), code],
        )

    # Backfill variant_code/period_number/fiscal_year for existing periods
    # Default: K4 calendar variant
    conn.execute(
        "UPDATE fiscal_periods SET variant_code = 'K4' WHERE variant_code IS NULL"
    )
    conn.execute(
        """
        UPDATE fiscal_periods
        SET period_number = CAST(SUBSTR(period_name, 6, 2) AS INTEGER),
            fiscal_year   = CAST(SUBSTR(period_name, 1, 4) AS INTEGER)
        WHERE period_number IS NULL OR fiscal_year IS NULL
        """
    )


def _seed_controlling_structure(conn: duckdb.DuckDBPyConnection) -> None:
    """Seed Operating Concern + Controlling Area (CO organizational structure)."""
    conn.execute(
        """
        INSERT INTO operating_concerns (code, name, currency, is_active, created_at)
        SELECT 'OC_PSP_GLOBAL', 'PSP Global Operating Concern', 'VND', TRUE, ?
        WHERE NOT EXISTS (SELECT 1 FROM operating_concerns WHERE code = 'OC_PSP_GLOBAL')
        """,
        [utcnow()],
    )
    conn.execute(
        """
        INSERT INTO controlling_areas (code, name, currency, fiscal_year_variant, chart_of_accounts, operating_concern, is_active, created_at)
        SELECT 'CA_PSP', 'PSP Vietnam Controlling Area', 'VND', 'K4', 'PSP_COA', 'OC_PSP_GLOBAL', TRUE, ?
        WHERE NOT EXISTS (SELECT 1 FROM controlling_areas WHERE code = 'CA_PSP')
        """,
        [utcnow()],
    )
    # Backfill controlling_area on existing CO objects
    conn.execute("UPDATE company_codes SET controlling_area = 'CA_PSP' WHERE controlling_area IS NULL")
    conn.execute("UPDATE cost_centers SET controlling_area = 'CA_PSP' WHERE controlling_area IS NULL")
    conn.execute("UPDATE profit_centers SET controlling_area = 'CA_PSP' WHERE controlling_area IS NULL")
    conn.execute("UPDATE internal_orders SET controlling_area = 'CA_PSP' WHERE controlling_area IS NULL")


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


def _seed_cost_elements(conn: duckdb.DuckDBPyConnection) -> None:
    """Seed Primary cost elements (linked to GL expense/revenue) and Secondary."""
    # Primary: one CE per expense or revenue GL account
    # Category: '01' = primary cost, '11' = revenue
    primary_ces: list[tuple[str, str, str, str]] = [
        ("CE_611", "Acquiring Bank Fee CE",     "01", "611"),
        ("CE_612", "Card Network Fee CE",       "01", "612"),
        ("CE_613", "Bank Service Fee CE",       "01", "613"),
        ("CE_635", "FX Loss CE",                "01", "635"),
        ("CE_641", "Marketing Cost CE",         "01", "641"),
        ("CE_642", "Compliance Cost CE",        "01", "642"),
        ("CE_811", "Fraud Loss CE",             "01", "811"),
        ("CE_821", "Chargeback Loss CE",        "01", "821"),
        ("CE_511", "Transaction Fee Revenue CE","11", "511"),
        ("CE_512", "FX Revenue CE",             "11", "512"),
        ("CE_515", "Interest Income CE",        "11", "515"),
    ]
    for code, name, category, gl in primary_ces:
        conn.execute(
            """
            INSERT INTO cost_elements (code, name, cost_element_type, category, gl_account_code, controlling_area, is_active, created_at)
            SELECT ?, ?, 'PRIMARY', ?, ?, 'CA_PSP', TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM cost_elements WHERE code = ?)
            """,
            [code, name, category, gl, utcnow(), code],
        )

    # Secondary: used only in CO for assessment (42) or distribution (43)
    secondary_ces: list[tuple[str, str, str]] = [
        ("SCE_DIST_RENT",  "Rent Distribution",       "43"),
        ("SCE_DIST_UTIL",  "Utility Distribution",    "43"),
        ("SCE_ASMT_IT",    "IT Service Assessment",   "42"),
        ("SCE_ASMT_ADMIN", "Admin Service Assessment","42"),
        ("SCE_ALLOC_943",  "Legacy CO Clearing (943)","43"),  # keeps compat with old rules
    ]
    for code, name, category in secondary_ces:
        conn.execute(
            """
            INSERT INTO cost_elements (code, name, cost_element_type, category, gl_account_code, controlling_area, is_active, created_at)
            SELECT ?, ?, 'SECONDARY', ?, NULL, 'CA_PSP', TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM cost_elements WHERE code = ?)
            """,
            [code, name, category, utcnow(), code],
        )


def _seed_statistical_key_figures(conn: duckdb.DuckDBPyConnection) -> None:
    """Seed SKF masters + sample values cho period 2026-05 và 2026-06."""
    skfs = [
        ("SKF_HEADCOUNT", "Số nhân viên",     "PERSON",      "FIXED"),
        ("SKF_AREA",      "Diện tích văn phòng","SQM",       "FIXED"),
        ("SKF_TXN_VOL",   "Số giao dịch",     "TRANSACTION", "TOTAL"),
        ("SKF_CPU_HRS",   "Giờ CPU sử dụng",  "HOUR",        "TOTAL"),
    ]
    for code, name, uom, category in skfs:
        conn.execute(
            """
            INSERT INTO statistical_key_figures (code, name, unit_of_measure, category, controlling_area, is_active, created_at)
            SELECT ?, ?, ?, ?, 'CA_PSP', TRUE, ?
            WHERE NOT EXISTS (SELECT 1 FROM statistical_key_figures WHERE code = ?)
            """,
            [code, name, uom, category, utcnow(), code],
        )

    # Sample SKF values for cost centers (period 2026-05)
    sample_values = [
        ("SKF_HEADCOUNT", "FIN",  "2026-05", 15),
        ("SKF_HEADCOUNT", "RISK", "2026-05", 10),
        ("SKF_HEADCOUNT", "TECH", "2026-05", 25),
        ("SKF_HEADCOUNT", "OPS",  "2026-05", 30),
        ("SKF_AREA",      "FIN",  "2026-05", 200),
        ("SKF_AREA",      "RISK", "2026-05", 150),
        ("SKF_AREA",      "TECH", "2026-05", 350),
        ("SKF_AREA",      "OPS",  "2026-05", 400),
    ]
    for skf, cc, period, value in sample_values:
        conn.execute(
            """
            INSERT INTO skf_values (id, skf_code, cost_center_code, period_name, value, posted_by, posted_at)
            SELECT ?, ?, ?, ?, ?, 'system@psp.vn', ?
            WHERE NOT EXISTS (
                SELECT 1 FROM skf_values
                WHERE skf_code = ? AND cost_center_code = ? AND period_name = ?
            )
            """,
            [str(uuid4()), skf, cc, period, value, utcnow(), skf, cc, period],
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
        ("2024-01", "2024-01-01", "2024-01-31", "OPEN"),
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
