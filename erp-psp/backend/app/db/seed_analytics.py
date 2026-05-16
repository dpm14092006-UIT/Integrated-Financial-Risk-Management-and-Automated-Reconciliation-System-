"""
Optional demo seed: generates realistic PSP analytics/documents only when enabled.
"""

from __future__ import annotations

import json
import math
import random
import uuid
from datetime import date, datetime, timedelta, timezone

import duckdb

# ──────────────────────────────────────────────────────────────────────────────
# Config
# ──────────────────────────────────────────────────────────────────────────────
SEED = 42
random.seed(SEED)

START_DATE = date(2026, 1, 1)
END_DATE = date(2026, 5, 10)
DAYS = (END_DATE - START_DATE).days  # 129 days

MERCHANTS = [
    ("MRC001", "Saigon Retail Hub",       "VCB",     "VND", "STANDARD"),
    ("MRC002", "Hanoi Digital Mart",      "CTB",     "VND", "STANDARD"),
    ("MRC003", "Da Nang Travel Pay",      "VCB",     "VND", "ELEVATED"),
    ("MRC004", "Mekong Game Studio",      "TCB",     "VND", "STANDARD"),
    ("MRC005", "Cross Border Crypto",     "BINANCE", "USDT","HIGH"),
]

ACCOUNT_CODES = {
    "1121": "VCB VND",
    "1122": "Citibank USD",
    "1123": "Binance USDT",
    "1131": "E-wallet Clearing",
    "1281": "Payment Gateway Clearing",
    "131":  "Merchant Receivable",
    "331":  "Merchant Payable",
    "511":  "Transaction Fee Revenue",
    "611":  "Acquiring Bank Fee",
    "612":  "Card Network Fee",
    "613":  "Bank Service Fee",
    "635":  "FX Loss",
    "831":  "Unrealized FX Gain/Loss",
}

VENDORS = [
    ("VND001", "VCB Services",    "BANK_FEE"),
    ("VND002", "AWS Vietnam",     "CLOUD_INFRA"),
    ("VND003", "Deloitte VN",     "COMPLIANCE_COST"),
    ("VND004", "Google Cloud",    "CLOUD_INFRA"),
    ("VND005", "FPT Telecom",     "BANK_FEE"),
    ("VND006", "KPMG Vietnam",    "COMPLIANCE_COST"),
    ("VND007", "Meta Ads VN",     "MARKETING"),
    ("VND008", "Payroll Bureau",  "SALARY"),
]


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────
def _uid() -> str:
    return str(uuid.uuid4())


def _ts(d: date, hour: int | None = None) -> datetime:
    h = hour if hour is not None else random.randint(7, 22)
    return datetime(d.year, d.month, d.day, h, random.randint(0, 59), random.randint(0, 59), tzinfo=timezone.utc)


def _random_date(start: date = START_DATE, end: date = END_DATE) -> date:
    delta = (end - start).days
    return start + timedelta(days=random.randint(0, delta))


def _amount_vnd() -> float:
    """Realistic PSP transaction amount distribution."""
    r = random.random()
    if r < 0.35:
        # small: 50k – 5M
        return round(random.uniform(50_000, 5_000_000) / 10_000) * 10_000
    elif r < 0.70:
        # medium: 5M – 50M
        return round(random.uniform(5_000_000, 50_000_000) / 100_000) * 100_000
    elif r < 0.90:
        # large: 50M – 500M
        return round(random.uniform(50_000_000, 500_000_000) / 1_000_000) * 1_000_000
    else:
        # very large: 500M – 5B
        return round(random.uniform(500_000_000, 5_000_000_000) / 5_000_000) * 5_000_000


def _risk_score(amount: float, channel: str, currency: str) -> float:
    """Compute a realistic rule-based risk score (fallback scoring logic)."""
    base = 0.05
    base += min(math.log(amount + 1) / 35, 0.3)          # amount_log factor
    if channel == "CRYPTO":
        base += 0.30
    elif channel == "EWALLET" and amount > 50_000_000:
        base += 0.10
    if currency in ("USDT", "USD") and channel == "CRYPTO":
        base += 0.15
    # round number bonus
    if amount % 1_000_000 == 0:
        base += 0.05
    # add noise
    base += random.gauss(0, 0.03)
    return max(0.01, min(0.99, base))


def _risk_level(score: float) -> str:
    if score < 0.25:
        return "LOW"
    elif score < 0.50:
        return "MEDIUM"
    elif score < 0.75:
        return "HIGH"
    return "CRITICAL"


def ensure_min_transactions(conn: duckdb.DuckDBPyConnection, target: int = 5000) -> int:
    """Ensure `transactions` has at least `target` rows. Returns inserted rows."""
    current = int(conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] or 0)
    if current >= target:
        return 0

    to_add = target - current
    _seed_transactions_only(conn, to_add)
    return to_add


def _seed_transactions_only(conn: duckdb.DuckDBPyConnection, count: int) -> None:
    if count <= 0:
        return

    existing = conn.execute(
        """
        SELECT
          COALESCE(MAX(CAST(REGEXP_EXTRACT(txn_ref, 'PSP-([0-9]+)$', 1) AS BIGINT)), 0)
        FROM transactions
        WHERE txn_ref LIKE 'PSP-%'
        """
    ).fetchone()[0]
    start_idx = int(existing or 0) + 1

    currencies = ["VND", "USD", "USDT"]
    channels = ["FIAT", "EWALLET", "CRYPTO"]
    directions = ["INBOUND", "OUTBOUND"]
    banks = ["VCB", "CTB", "TCB", "BIDV", "ACB", "VPB", "BINANCE"]
    merchant_codes = [m[0] for m in MERCHANTS]

    for offset in range(count):
        idx = start_idx + offset
        txn_ref = f"PSP-{idx:07d}"
        d = _random_date(START_DATE, END_DATE)
        ts = _ts(d)
        currency = random.choices(currencies, weights=[0.86, 0.11, 0.03], k=1)[0]
        channel = "CRYPTO" if currency == "USDT" else random.choices(channels, weights=[0.62, 0.35, 0.03], k=1)[0]
        direction = random.choice(directions)
        amount = _amount_vnd()
        if currency == "USD":
            amount = max(1.0, amount / 25_000.0)
        elif currency == "USDT":
            amount = max(1.0, amount / 24_000.0)

        conn.execute(
            """
            INSERT INTO transactions (
              id, txn_ref, txn_date, value_date, amount, currency,
              channel, direction, txn_type,
              original_txn_ref, counterparty_bank, counterparty_account, merchant_code,
              transaction_status, ledger_status, risk_status, workflow_status, compliance_status,
              classification, pre_screen_result, risk_score, risk_reason_codes,
              sla_deadline, assigned_to, raw_payload, created_at
            )
            VALUES (
              uuid(), ?, ?, ?, ?, ?,
              ?, ?, 'NORMAL',
              NULL, ?, ?, ?,
              'RECEIVED', 'NONE', 'UNSCORED', 'NONE', 'NOT_APPLICABLE',
              NULL, NULL, NULL, NULL,
              NULL, NULL, NULL, CURRENT_TIMESTAMP
            )
            """,
            [
                txn_ref,
                ts,
                d,
                float(amount),
                currency,
                channel,
                direction,
                random.choice(banks),
                f"{random.randint(10**9, 10**10 - 1)}",
                random.choice(merchant_codes),
            ],
        )


# ──────────────────────────────────────────────────────────────────────────────
# FX Rates
# ──────────────────────────────────────────────────────────────────────────────
def _seed_fx_rates(conn: duckdb.DuckDBPyConnection) -> None:
    # Check existing (seed.py already inserts 5)
    existing = conn.execute("SELECT COUNT(*) FROM fx_rates").fetchone()[0]
    if existing >= 90:
        return

    rows = []
    base_usd = 25_450.0
    base_eur = 27_200.0
    for i in range(DAYS + 1):
        d = START_DATE + timedelta(days=i)
        usd_rate = base_usd * (1 + random.gauss(0, 0.002))
        usdt_rate = usd_rate * 0.999
        eur_rate = base_eur * (1 + random.gauss(0, 0.002))
        src = "SBV" if d.weekday() < 5 else "MANUAL"
        for (fc, tc, rate) in [
            ("USD", "VND", usd_rate),
            ("USDT", "VND", usdt_rate),
            ("EUR", "VND", eur_rate),
        ]:
            rows.append((_uid(), str(d), fc, tc, round(rate, 2), src))

    conn.executemany(
        "INSERT OR IGNORE INTO fx_rates (id, rate_date, from_currency, to_currency, rate, source) VALUES (?,?,?,?,?,?)",
        rows,
    )
    print(f"  [fx_rates] inserted {len(rows)} rows")


# ──────────────────────────────────────────────────────────────────────────────
# Transactions + Bank Statements + Reconciliation
# ──────────────────────────────────────────────────────────────────────────────
def _seed_transactions_and_recon(conn: duckdb.DuckDBPyConnection) -> None:
    # Fetch account IDs
    account_rows = conn.execute("SELECT id, code FROM accounts").fetchall()
    account_map = {code: aid for aid, code in account_rows}

    fiscal_period_rows = conn.execute("SELECT id, period_name FROM fiscal_periods").fetchall()
    fp_map = {pn: fid for fid, pn in fiscal_period_rows}  # period_name -> UUID

    txn_rows = []
    stmt_rows = []
    recon_rows = []
    risk_rows = []
    audit_rows = []
    je_rows = []
    jl_rows = []

    CHANNELS = [
        ("FIAT",    "VND",  "VCB",     0.45),
        ("FIAT",    "VND",  "CTB",     0.20),
        ("EWALLET", "VND",  "MOMO",    0.20),
        ("EWALLET", "VND",  "ZALOPAY", 0.05),
        ("CRYPTO",  "USDT", "BINANCE", 0.10),
    ]
    channel_choices = [(ch, cur, bank) for ch, cur, bank, _ in CHANNELS]
    channel_weights = [w for _, _, _, w in CHANNELS]

    TXN_TOTAL = 3000
    print(f"  Generating {TXN_TOTAL} transactions...")

    for i in range(TXN_TOTAL):
        txn_date = _random_date()
        merchant = random.choice(MERCHANTS)
        channel, currency, bank = random.choices(channel_choices, weights=channel_weights, k=1)[0]

        if currency == "USDT":
            amount = round(random.uniform(10, 50_000), 2)
        else:
            amount = _amount_vnd()

        direction = "OUTBOUND" if random.random() < 0.60 else "INBOUND"
        txn_type_r = random.random()
        if txn_type_r < 0.88:
            txn_type = "NORMAL"
        elif txn_type_r < 0.93:
            txn_type = "SETTLEMENT"
        elif txn_type_r < 0.96:
            txn_type = "FEE"
        elif txn_type_r < 0.98:
            txn_type = "REFUND"
        else:
            txn_type = "CHARGEBACK"

        risk_score = _risk_score(amount if currency == "VND" else amount * 25_450, channel, currency)
        risk_level = _risk_level(risk_score)

        # transaction_status
        r = random.random()
        txn_status = "COMPLETED" if r < 0.88 else ("PROCESSING" if r < 0.93 else ("FAILED" if r < 0.96 else "ON_HOLD"))

        # risk_status
        if risk_level in ("HIGH", "CRITICAL"):
            rsk_status = random.choice(["UNDER_REVIEW", "SCORED", "BLOCKED"])
        else:
            rsk_status = random.choice(["SCORED", "CLEARED", "SCORED", "SCORED"])

        # workflow_status
        wf_status = "AUTO_PROCESSED" if risk_level == "LOW" else random.choice(["AUTO_PROCESSED", "IN_WORKLIST", "RESOLVED", "ESCALATED"])

        # compliance_status
        if risk_level == "CRITICAL" and random.random() < 0.5:
            comp_status = random.choice(["FLAGGED", "STR_DRAFTED", "CLEARED"])
        else:
            comp_status = "NOT_APPLICABLE"

        txn_id = _uid()
        txn_ref = f"TXN{txn_date.strftime('%Y%m%d')}{random.randint(100000, 999999)}"
        ts = _ts(txn_date)

        txn_rows.append((
            txn_id, txn_ref, ts.isoformat(), str(txn_date),
            round(amount, 6), currency, channel, direction, txn_type,
            bank, merchant[0], txn_status, rsk_status, wf_status, comp_status,
            round(risk_score, 6),
        ))

        # Risk score row
        rs_id = _uid()
        reason_codes = []
        if channel == "CRYPTO":
            reason_codes.append("R_CRYPTO_CHANNEL")
        if amount > 500_000_000:
            reason_codes.append("R_HIGH_AMOUNT")
        if risk_level in ("HIGH", "CRITICAL"):
            reason_codes.append("R_RULE_THRESHOLD")
        risk_rows.append((
            rs_id, txn_id, round(risk_score, 6), round(risk_score * 0.9, 6),
            round(risk_score * 1.1, 6), round(risk_score * 0.95, 6),
            risk_level, json.dumps(reason_codes), False, "fallback-v1",
        ))

        # Bank statement (90% matching transactions)
        if txn_status == "COMPLETED" and random.random() < 0.95:
            # Decide match outcome
            match_r = random.random()
            if match_r < 0.94:
                matched_status = "MATCHED"
            elif match_r < 0.97:
                matched_status = "PARTIAL"
            elif match_r < 0.99:
                matched_status = "UNMATCHED"
            else:
                matched_status = "PENDING"

            # For PARTIAL: add small fee difference
            stmt_amount = amount
            if matched_status == "PARTIAL":
                fee_pct = random.choice([0.003, 0.005, 0.0055])
                stmt_amount = round(amount * (1 - fee_pct), 6)

            stmt_id = _uid()
            stmt_ref = f"STM-{bank}-{txn_date.strftime('%Y%m%d')}-{random.randint(1000, 9999)}"
            file_hash = f"sha256_weekly_{bank}_{txn_date.isocalendar().week}_{txn_date.year}"
            stmt_rows.append((
                stmt_id, stmt_ref, bank, str(txn_date), str(txn_date),
                round(stmt_amount, 6), currency,
                f"TXN REF {txn_ref[:20]}",
                "NORMAL", matched_status, f"line_hash_{i}", file_hash,
            ))

            # Reconciliation result
            diff_amount = round(amount - stmt_amount, 6)
            diff_reason = None
            if matched_status == "PARTIAL":
                diff_reason = random.choice(["BANK_FEE", "MDR", "FX_DIFFERENCE", "ROUNDING"])

            match_type = matched_status if matched_status != "PENDING" else "PENDING_MANUAL"
            recon_rows.append((
                _uid(), stmt_id, txn_id, match_type, "ONE_TO_ONE",
                diff_amount, diff_reason,
                "finance@psp.vn" if matched_status == "PARTIAL" else None,
            ))

            # Audit trail for posted items
            if matched_status == "MATCHED":
                audit_rows.append((
                    _uid(), "reconciliation_result", stmt_id, "CREATE",
                    "finance@psp.vn", ts.isoformat(), None, None, None, None,
                ))

        # Journal entries for COMPLETED FIAT/EWALLET transactions
        if txn_status == "COMPLETED" and channel != "CRYPTO" and random.random() < 0.65:
            dr_acc = account_map.get("1121") or account_map.get("1131")
            cr_acc = account_map.get("331")
            if dr_acc and cr_acc:
                je_id = _uid()
                je_ref = f"JV-{txn_date.strftime('%Y%m%d')}-{random.randint(100, 999)}"
                period_name = f"{txn_date.year}-{txn_date.month:02d}"
                je_rows.append((
                    je_id, str(txn_date), str(txn_date), je_ref,
                    f"Settlement {txn_ref}", "finance@psp.vn", "POSTED",
                    "chief@psp.vn", fp_map.get(period_name), "AUTO",
                ))
                # DR: clearing account
                jl_rows.append((_uid(), je_id, dr_acc, round(amount, 6), 0, currency, 1.0, f"Debit {txn_ref}"))
                # CR: merchant payable
                jl_rows.append((_uid(), je_id, cr_acc, 0, round(amount, 6), currency, 1.0, f"Credit {txn_ref}"))

                # Fee entry (80% of settlement JEs)
                if random.random() < 0.8:
                    fee_pct = random.choice([0.003, 0.005])
                    fee_amt = round(amount * fee_pct, 6)
                    je_fee_id = _uid()
                    fee_acc_dr = account_map.get("611")
                    fee_acc_cr = account_map.get("131")
                    if fee_acc_dr and fee_acc_cr and fee_amt > 0:
                        je_rows.append((
                            je_fee_id, str(txn_date), str(txn_date),
                            f"FEE-{je_ref}", f"Fee {txn_ref}",
                            "finance@psp.vn", "POSTED", "chief@psp.vn", fp_map.get(period_name), "AUTO",
                        ))
                        jl_rows.append((_uid(), je_fee_id, fee_acc_dr, fee_amt, 0, "VND", 1.0, "Bank fee DR"))
                        jl_rows.append((_uid(), je_fee_id, fee_acc_cr, 0, fee_amt, "VND", 1.0, "Fee receivable CR"))

    # Batch insert transactions
    conn.executemany(
        """INSERT INTO transactions
           (id, txn_ref, txn_date, value_date, amount, currency, channel, direction, txn_type,
            counterparty_bank, merchant_code, transaction_status, risk_status, workflow_status,
            compliance_status, risk_score)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        txn_rows,
    )
    print(f"  [transactions] inserted {len(txn_rows)} rows")

    conn.executemany(
        """INSERT INTO risk_scores
           (id, transaction_id, score, pre_screen_score, ml_score, rule_score,
            risk_level, reason_codes, is_fallback, model_version)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        risk_rows,
    )
    print(f"  [risk_scores] inserted {len(risk_rows)} rows")

    conn.executemany(
        """INSERT INTO bank_statements
           (id, statement_ref, bank_code, txn_date, value_date, amount, currency,
            description, txn_type, matched_status, content_hash, file_hash)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        stmt_rows,
    )
    print(f"  [bank_statements] inserted {len(stmt_rows)} rows")

    conn.executemany(
        """INSERT INTO reconciliation_results
           (id, statement_id, transaction_id, match_type, match_cardinality,
            difference_amount, difference_reason, resolved_by)
           VALUES (?,?,?,?,?,?,?,?)""",
        recon_rows,
    )
    print(f"  [reconciliation_results] inserted {len(recon_rows)} rows")

    if je_rows:
        conn.executemany(
            """INSERT INTO journal_entries
               (id, entry_date, posting_date, reference, description,
                created_by, status, approved_by, fiscal_period_id, approval_level_required)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            je_rows,
        )
        conn.executemany(
            """INSERT INTO journal_lines
               (id, entry_id, account_id, debit, credit, currency, exchange_rate, memo)
               VALUES (?,?,?,?,?,?,?,?)""",
            jl_rows,
        )
        print(f"  [journal_entries] inserted {len(je_rows)} entries, {len(jl_rows)} lines")

    if audit_rows:
        conn.executemany(
            """INSERT INTO audit_trail
               (id, entity_type, entity_id, action, performed_by, performed_at,
                field_name, old_value, new_value, reason)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            audit_rows,
        )
        print(f"  [audit_trail] inserted {len(audit_rows)} rows")


# ──────────────────────────────────────────────────────────────────────────────
# Invoices (AR)
# ──────────────────────────────────────────────────────────────────────────────
def _seed_invoices(conn: duckdb.DuckDBPyConnection) -> None:
    today = date(2026, 5, 10)
    rows = []

    # 40 PAID
    for i in range(40):
        paid_date = _random_date(START_DATE, date(2026, 4, 30))
        due = paid_date + timedelta(days=random.randint(7, 30))
        merchant = random.choice(MERCHANTS)
        amt = _amount_vnd() / 10  # invoices smaller than txns
        rows.append((
            _uid(), f"INV-2026-{1000+i}", merchant[0], merchant[1],
            round(amt, 6), "VND", str(due),
            f"Phí dịch vụ tháng {paid_date.month:02d}/2026",
            "PAID", f"PAY-{random.randint(10000,99999)}", str(_ts(paid_date)),
        ))

    # 10 SENT (due in future)
    for i in range(10):
        due = today + timedelta(days=random.randint(5, 30))
        merchant = random.choice(MERCHANTS)
        amt = _amount_vnd() / 10
        rows.append((
            _uid(), f"INV-2026-{1040+i}", merchant[0], merchant[1],
            round(amt, 6), "VND", str(due),
            f"Hóa đơn dịch vụ Q2/2026", "SENT", None, None,
        ))

    # 7 OVERDUE
    for i in range(7):
        due = today - timedelta(days=random.randint(1, 60))
        merchant = random.choice(MERCHANTS)
        amt = _amount_vnd() / 15
        rows.append((
            _uid(), f"INV-2026-{1050+i}", merchant[0], merchant[1],
            round(amt, 6), "VND", str(due),
            f"Hóa đơn quá hạn tháng {due.month:02d}/2026", "OVERDUE", None, None,
        ))

    # 3 DRAFT
    for i in range(3):
        due = today + timedelta(days=random.randint(15, 45))
        merchant = random.choice(MERCHANTS)
        amt = _amount_vnd() / 20
        rows.append((
            _uid(), f"INV-2026-{1057+i}", merchant[0], merchant[1],
            round(amt, 6), "VND", str(due),
            f"Hóa đơn nháp", "DRAFT", None, None,
        ))

    conn.executemany(
        """INSERT INTO invoices
           (id, invoice_ref, merchant_id, merchant, amount, currency, due_date,
            description, status, payment_ref, paid_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        rows,
    )
    print(f"  [invoices] inserted {len(rows)} rows")


# ──────────────────────────────────────────────────────────────────────────────
# Bills (AP)
# ──────────────────────────────────────────────────────────────────────────────
def _seed_bills(conn: duckdb.DuckDBPyConnection) -> None:
    today = date(2026, 5, 10)
    rows = []

    # 25 PAID
    for i in range(25):
        vendor = random.choice(VENDORS)
        paid_date = _random_date(START_DATE, date(2026, 4, 30))
        due = paid_date + timedelta(days=random.randint(7, 30))
        amt = random.uniform(5_000_000, 500_000_000)
        rows.append((
            _uid(), vendor[0], vendor[1], round(amt, 6), "VND",
            str(due), f"BILL-2026-{1000+i}", vendor[2],
            "PAID", "chief@psp.vn", str(_ts(paid_date)), str(_ts(paid_date)),
        ))

    # 12 APPROVED (pending payment)
    for i in range(12):
        vendor = random.choice(VENDORS)
        due = today + timedelta(days=random.randint(3, 20))
        amt = random.uniform(5_000_000, 300_000_000)
        rows.append((
            _uid(), vendor[0], vendor[1], round(amt, 6), "VND",
            str(due), f"BILL-2026-{1025+i}", vendor[2],
            "APPROVED", "chief@psp.vn", str(_ts(today - timedelta(days=1))), None,
        ))

    # 8 PENDING (awaiting approval)
    for i in range(8):
        vendor = random.choice(VENDORS)
        due = today + timedelta(days=random.randint(7, 30))
        amt = random.uniform(10_000_000, 200_000_000)
        rows.append((
            _uid(), vendor[0], vendor[1], round(amt, 6), "VND",
            str(due), f"BILL-2026-{1037+i}", vendor[2],
            "PENDING", None, None, None,
        ))

    conn.executemany(
        """INSERT INTO bills
           (id, vendor_id, vendor_name, amount, currency, due_date, bill_ref, category,
            status, approved_by, approved_at, paid_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        rows,
    )
    print(f"  [bills] inserted {len(rows)} rows")


# ──────────────────────────────────────────────────────────────────────────────
# Pending journal entries (DRAFT + PENDING_APPROVAL)
# ──────────────────────────────────────────────────────────────────────────────
def _seed_pending_journals(conn: duckdb.DuckDBPyConnection) -> None:
    account_rows = conn.execute("SELECT id, code FROM accounts").fetchall()
    account_map = {code: aid for aid, code in account_rows}
    fp_rows = conn.execute("SELECT id, period_name FROM fiscal_periods").fetchall()
    fp_map = {pn: fid for fid, pn in fp_rows}
    today = date(2026, 5, 10)

    je_rows = []
    jl_rows = []

    # 30 PENDING_APPROVAL
    for i in range(30):
        d = today - timedelta(days=random.randint(0, 7))
        amount = _amount_vnd()
        je_id = _uid()
        dr = account_map.get("131")
        cr = account_map.get("511")
        if not (dr and cr):
            continue
        fp_id = fp_map.get(f"{d.year}-{d.month:02d}")
        je_rows.append((
            je_id, str(d), None, f"JV-PEND-{1000+i}",
            f"Bút toán chờ duyệt #{i+1}", "finance@psp.vn",
            "PENDING_APPROVAL", None, fp_id, "ACCOUNTANT",
        ))
        jl_rows.append((_uid(), je_id, dr, round(amount, 6), 0, "VND", 1.0, "DR pending"))
        jl_rows.append((_uid(), je_id, cr, 0, round(amount, 6), "VND", 1.0, "CR pending"))

    # 10 DRAFT
    for i in range(10):
        d = today
        amount = _amount_vnd()
        je_id = _uid()
        dr = account_map.get("1281")
        cr = account_map.get("331")
        if not (dr and cr):
            continue
        fp_id = fp_map.get(f"{d.year}-{d.month:02d}")
        je_rows.append((
            je_id, str(d), None, f"JV-DRAFT-{1000+i}",
            f"Bút toán nháp #{i+1}", "finance@psp.vn",
            "DRAFT", None, fp_id, "AUTO",
        ))
        jl_rows.append((_uid(), je_id, dr, round(amount, 6), 0, "VND", 1.0, "DR draft"))
        jl_rows.append((_uid(), je_id, cr, 0, round(amount, 6), "VND", 1.0, "CR draft"))

    if je_rows:
        conn.executemany(
            """INSERT INTO journal_entries
               (id, entry_date, posting_date, reference, description,
                created_by, status, approved_by, fiscal_period_id, approval_level_required)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            je_rows,
        )
        conn.executemany(
            """INSERT INTO journal_lines
               (id, entry_id, account_id, debit, credit, currency, exchange_rate, memo)
               VALUES (?,?,?,?,?,?,?,?)""",
            jl_rows,
        )
        print(f"  [journal_entries pending] inserted {len(je_rows)} entries")


# ──────────────────────────────────────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────────────────────────────────────
def seed_analytics(
    conn: duckdb.DuckDBPyConnection,
    *,
    include_transactions: bool = True,
    include_documents: bool = True,
) -> None:
    if not include_transactions and not include_documents:
        return

    print("[seed_analytics] Starting analytics data generation...")
    _seed_fx_rates(conn)
    if include_transactions:
        _seed_transactions_and_recon(conn)
    if include_documents:
        _seed_invoices(conn)
        _seed_bills(conn)
        _seed_pending_journals(conn)
    print("[seed_analytics] Done - all tables populated")
