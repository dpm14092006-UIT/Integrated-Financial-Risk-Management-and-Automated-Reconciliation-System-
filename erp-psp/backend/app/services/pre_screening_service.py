"""Pre-screening service — chạy TRƯỚC khi ghi ledger.

Thứ tự kiểm tra (ưu tiên từ cao xuống thấp):
1. CRITICAL sanction/blacklist → chặn ngay, ON_HOLD, không cần ML
2. HIGH blacklist → cảnh báo, vẫn tiếp tục nhưng flag rõ
3. Velocity rule check → cảnh báo
4. Missing required fields → VALIDATION_FAILED
5. → CLEARED nếu qua hết
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from datetime import datetime, timezone, timedelta

import duckdb

from app.services import audit_service
from app.services import governance_service


@dataclass
class PreScreenResult:
    passed: bool                      # False → transaction bị block
    reason_codes: list[str] = field(default_factory=list)
    severity: str = "LOW"             # LOW / MEDIUM / HIGH / CRITICAL
    blacklist_hits: list[dict] = field(default_factory=list)
    velocity_flags: list[str] = field(default_factory=list)
    recommendation: str = "PROCEED"  # PROCEED / REVIEW / BLOCK


# ── PUBLIC API ────────────────────────────────────────────────────────────────

def screen(
    conn: duckdb.DuckDBPyConnection,
    *,
    txn_id: str,
    counterparty_account: str | None = None,
    counterparty_bank: str | None = None,
    counterparty_name: str | None = None,
    merchant_code: str | None = None,
    amount: Decimal,
    currency: str,
    channel: str,
    txn_ref: str,
    performed_by: str = "system",
) -> PreScreenResult:
    """Chạy toàn bộ pre-screening pipeline. Trả về PreScreenResult."""
    reason_codes: list[str] = []
    blacklist_hits: list[dict] = []
    velocity_flags: list[str] = []
    max_severity = "LOW"

    # 1. Exact-match blacklist / sanction check
    targets: list[tuple[str, str | None]] = []
    if counterparty_account:
        targets.append(("COUNTERPARTY_ACCOUNT", counterparty_account))
    if counterparty_bank:
        targets.append(("BANK_CODE", counterparty_bank))
    if merchant_code:
        targets.append(("MERCHANT_CODE", merchant_code))

    for entry_type, value in targets:
        hits = _check_blacklist(conn, entry_type, value)
        for hit in hits:
            blacklist_hits.append(hit)
            reason_codes.append(f"BLACKLIST_{hit['list_name']}")
            max_severity = _max_severity(max_severity, hit["severity"])

    # 1b. Fuzzy name match for sanctions screening (OFAC/UN/SBV name lists)
    if counterparty_name:
        fuzzy_hits = fuzzy_check_name_blacklist(conn, counterparty_name)
        for hit in fuzzy_hits:
            blacklist_hits.append(hit)
            reason_codes.append(f"BLACKLIST_FUZZY_{hit['list_name']}")
            max_severity = _max_severity(max_severity, hit["severity"])

    # 2. Velocity check (rule-based — đơn giản, không cần ML)
    velocity_flags = _check_velocity(
        conn,
        txn_ref=txn_ref,
        amount=amount,
        currency=currency,
        counterparty_account=counterparty_account,
        merchant_code=merchant_code,
    )
    if velocity_flags:
        reason_codes.extend(velocity_flags)
        max_severity = _max_severity(max_severity, "MEDIUM")

    # 3. High-value flag
    high_value_threshold = Decimal("1000000000")  # 1 tỷ VND
    if currency == "VND" and amount >= high_value_threshold:
        reason_codes.append("HIGH_VALUE_ALERT")
        max_severity = _max_severity(max_severity, "MEDIUM")

    # Kết luận
    blocked = max_severity == "CRITICAL" or any(
        h["severity"] == "CRITICAL" for h in blacklist_hits
    )
    recommendation = "BLOCK" if blocked else ("REVIEW" if max_severity in ("MEDIUM", "HIGH") else "PROCEED")

    result = PreScreenResult(
        passed=not blocked,
        reason_codes=reason_codes,
        severity=max_severity,
        blacklist_hits=blacklist_hits,
        velocity_flags=velocity_flags,
        recommendation=recommendation,
    )

    # Ghi audit trail
    audit_service.log(
        conn,
        entity_type="transaction",
        entity_id=txn_id,
        action="UPDATE",
        performed_by=performed_by,
        field_name="pre_screen_result",
        old_value="UNSCORED",
        new_value=recommendation,
        reason=", ".join(reason_codes) if reason_codes else None,
    )

    return result


def classify_transaction(
    *,
    ledger_valid: bool,
    recon_status: str,
    risk_score: float,
    risk_reason_codes: list[str],
    missing_data: bool = False,
    pre_screen_result: str = "PROCEED",
) -> str:
    """
    Ma trận phân loại cuối cùng.

    Priority (từ cao xuống thấp):
    1. Rule override (blacklist, sanction, pattern) → CRITICAL hoặc DANGEROUS
    2. Pre-screen block → CRITICAL
    3. Ledger invalid → PROBLEM (tối thiểu)
    4. Score-based + recon-based

    Returns: NORMAL | PROBLEM | DANGEROUS | CRITICAL
    """
    # Rule override — priority tuyệt đối
    if any(code in risk_reason_codes for code in [
        "BLACKLIST_INTERNAL_BLACKLIST", "BLACKLIST_OFAC", "BLACKLIST_UN_SANCTIONS",
        "BLACKLIST_EU_SANCTIONS", "BLACKLIST_SBV_WATCHLIST",
    ]):
        return "CRITICAL"

    if pre_screen_result == "BLOCK":
        return "CRITICAL"

    if any(code in risk_reason_codes for code in ["AML_TYPOLOGY", "SMURFING_DETECTED", "STRUCTURING_DETECTED"]):
        return "DANGEROUS"

    # Ledger invalid → tối thiểu PROBLEM
    if not ledger_valid:
        return "PROBLEM"

    # Missing data → tối thiểu PROBLEM (không auto-close)
    if missing_data:
        return "PROBLEM"

    # Score-based + recon (theo ma trận đã review)
    if risk_score >= 0.99:
        return "CRITICAL"

    if risk_score >= 0.95:
        return "DANGEROUS"

    # MATCHED nhưng risk medium → PROBLEM (đây là điểm sửa quan trọng so với logic cũ)
    if recon_status == "MATCHED" and risk_score < 0.85:
        return "NORMAL"

    if recon_status == "MATCHED" and 0.85 <= risk_score < 0.95:
        return "PROBLEM"

    if recon_status in ("PARTIAL", "UNMATCHED"):
        return "PROBLEM"

    if recon_status == "EXCEPTION":
        return "DANGEROUS"

    return "PROBLEM"


# ── PRIVATE HELPERS ───────────────────────────────────────────────────────────

def _normalize_for_fuzzy(s: str) -> str:
    """Strip Vietnamese accents + lowercase + collapse whitespace.
    Used for sanctions name matching where typos/transliteration are common.
    """
    import unicodedata
    nfkd = unicodedata.normalize("NFKD", s)
    no_accent = "".join(c for c in nfkd if not unicodedata.combining(c))
    return " ".join(no_accent.lower().split())


def fuzzy_check_name_blacklist(
    conn: duckdb.DuckDBPyConnection,
    counterparty_name: str,
    *,
    similarity_threshold: int = 85,
) -> list[dict]:
    """Fuzzy match against NAME_FUZZY blacklist entries (sanctions screening).

    Uses rapidfuzz token_sort_ratio for typo-tolerant matching that handles
    word reordering (e.g. "Smith John" vs "John Smith"). Returns hits with
    similarity ≥ threshold (0-100). For NAME_FUZZY entries, exact match is
    NOT enough — auditors expect fuzzy/phonetic coverage.
    """
    if not counterparty_name or not counterparty_name.strip():
        return []
    try:
        from rapidfuzz import fuzz
    except ImportError:
        # Graceful fallback if rapidfuzz unavailable
        return []

    candidates = conn.execute(
        """
        SELECT id, entry_type, value, list_name, reason, severity
        FROM blacklist_entries
        WHERE entry_type = 'NAME_FUZZY'
          AND is_active = TRUE
          AND (expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP)
        """
    ).fetchall()
    normalized_input = _normalize_for_fuzzy(counterparty_name)
    hits: list[dict] = []
    for row in candidates:
        normalized_candidate = _normalize_for_fuzzy(row[2])
        score = fuzz.token_sort_ratio(normalized_input, normalized_candidate)
        if score >= similarity_threshold:
            hits.append({
                "id": str(row[0]),
                "entry_type": row[1],
                "value": row[2],
                "list_name": row[3],
                "reason": row[4],
                "severity": row[5],
                "similarity": score,
                "match_type": "FUZZY",
            })
    return hits


def _check_blacklist(
    conn: duckdb.DuckDBPyConnection,
    entry_type: str,
    value: str,
) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, entry_type, value, list_name, reason, severity
        FROM blacklist_entries
        WHERE entry_type = ?
          AND UPPER(value) = UPPER(?)
          AND is_active = TRUE
          AND (expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP)
        """,
        [entry_type, value],
    ).fetchall()
    return [
        {
            "id": str(r[0]), "entry_type": r[1], "value": r[2],
            "list_name": r[3], "reason": r[4], "severity": r[5],
        }
        for r in rows
    ]


def _check_velocity(
    conn: duckdb.DuckDBPyConnection,
    *,
    txn_ref: str,
    amount: Decimal,
    currency: str,
    counterparty_account: str | None = None,
    merchant_code: str | None = None,
) -> list[str]:
    """Velocity check theo nhiều scope:
    - Global: tổng số giao dịch theo currency trong 1h/24h
    - Per-account: giao dịch của cùng counterparty_account
    - Per-merchant: giao dịch của cùng merchant

    Mỗi scope có threshold riêng để bắt được pattern khác nhau:
    - Global → DDoS / floods
    - Per-account → smurfing prep
    - Per-merchant → merchant misuse / merchant-side fraud
    """
    flags: list[str] = []
    now = datetime.now(timezone.utc)
    one_hour_ago = now - timedelta(hours=1)
    one_day_ago = now - timedelta(hours=24)

    # ── Global velocity (system-wide) ────────────────────────────────────────
    count_1h_global = conn.execute(
        """
        SELECT COUNT(*) FROM transactions
        WHERE currency = ? AND txn_date >= ?
          AND transaction_status NOT IN ('CANCELLED', 'VOIDED', 'REVERSED')
        """,
        [currency, one_hour_ago],
    ).fetchone()[0]
    if count_1h_global >= 20:
        flags.append("VELOCITY_1H_HIGH")

    count_24h_global = conn.execute(
        """
        SELECT COUNT(*) FROM transactions
        WHERE currency = ? AND txn_date >= ?
          AND transaction_status NOT IN ('CANCELLED', 'VOIDED', 'REVERSED')
        """,
        [currency, one_day_ago],
    ).fetchone()[0]
    if count_24h_global >= 200:
        flags.append("VELOCITY_24H_HIGH")

    # ── Per-account velocity (tighter thresholds) ────────────────────────────
    if counterparty_account:
        acc_1h = conn.execute(
            """
            SELECT COUNT(*) FROM transactions
            WHERE counterparty_account = ? AND txn_date >= ?
              AND transaction_status NOT IN ('CANCELLED', 'VOIDED', 'REVERSED')
            """,
            [counterparty_account, one_hour_ago],
        ).fetchone()[0]
        if acc_1h >= 10:
            flags.append("VELOCITY_ACCOUNT_1H_HIGH")

        acc_24h_row = conn.execute(
            """
            SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM transactions
            WHERE counterparty_account = ? AND txn_date >= ?
              AND currency = ?
              AND transaction_status NOT IN ('CANCELLED', 'VOIDED', 'REVERSED')
            """,
            [counterparty_account, one_day_ago, currency],
        ).fetchone()
        acc_24h_count, acc_24h_sum = acc_24h_row[0], Decimal(str(acc_24h_row[1] or 0))
        if acc_24h_count >= 50:
            flags.append("VELOCITY_ACCOUNT_24H_COUNT_HIGH")
        # ≥5B VND total per account in 24h → high risk
        if currency == "VND" and acc_24h_sum >= Decimal("5000000000"):
            flags.append("VELOCITY_ACCOUNT_24H_VOLUME_HIGH")

    # ── Per-merchant velocity ────────────────────────────────────────────────
    if merchant_code:
        mrc_24h_row = conn.execute(
            """
            SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM transactions
            WHERE merchant_code = ? AND txn_date >= ?
              AND currency = ?
              AND transaction_status NOT IN ('CANCELLED', 'VOIDED', 'REVERSED')
            """,
            [merchant_code, one_day_ago, currency],
        ).fetchone()
        mrc_24h_count, mrc_24h_sum = mrc_24h_row[0], Decimal(str(mrc_24h_row[1] or 0))
        if mrc_24h_count >= 500:
            flags.append("VELOCITY_MERCHANT_24H_COUNT_HIGH")
        if currency == "VND" and mrc_24h_sum >= Decimal("10000000000"):
            flags.append("VELOCITY_MERCHANT_24H_VOLUME_HIGH")

    # ── Round-amount heuristic (dấu hiệu smurfing) ───────────────────────────
    amount_int = int(amount)
    if amount_int > 0 and amount == amount_int and amount_int % 1_000_000 == 0:
        flags.append("ROUND_AMOUNT_ALERT")

    # ── Structuring detector (chia nhỏ tránh CTR threshold 300M VND) ─────────
    if counterparty_account and currency == "VND" and amount < Decimal("300000000"):
        near_threshold = conn.execute(
            """
            SELECT COUNT(*) FROM transactions
            WHERE counterparty_account = ?
              AND currency = 'VND'
              AND amount BETWEEN 250000000 AND 299999999
              AND txn_date >= ?
              AND transaction_status NOT IN ('CANCELLED', 'VOIDED', 'REVERSED')
            """,
            [counterparty_account, one_day_ago],
        ).fetchone()[0]
        if near_threshold >= 3:
            flags.append("STRUCTURING_DETECTED")

    # ── Smurfing detector: nhiều account khác nhau gửi → cùng receiver ───────
    if counterparty_account:
        seven_days_ago = now - timedelta(days=7)
        smurf_row = conn.execute(
            """
            SELECT COUNT(DISTINCT t2.counterparty_account) AS sender_count,
                   AVG(t2.amount) AS avg_amt,
                   STDDEV_SAMP(t2.amount) AS std_amt
            FROM transactions t2
            JOIN transactions t1 ON t1.merchant_code = t2.merchant_code
            WHERE t1.counterparty_account = ?
              AND t2.txn_date >= ?
              AND t2.transaction_status NOT IN ('CANCELLED', 'VOIDED', 'REVERSED')
            """,
            [counterparty_account, seven_days_ago],
        ).fetchone()
        if smurf_row and smurf_row[0]:
            sender_count = smurf_row[0]
            avg_amt = float(smurf_row[1] or 0)
            std_amt = float(smurf_row[2] or 0)
            # Suspicious: ≥10 distinct senders + low CV (≤0.2 = chia đều)
            cv = (std_amt / avg_amt) if avg_amt > 0 else 1.0
            if sender_count >= 10 and cv < 0.2:
                flags.append("SMURFING_DETECTED")

    return flags


def _max_severity(current: str, new: str) -> str:
    order = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
    return new if order.get(new, 0) > order.get(current, 0) else current


def get_approval_level(
    conn: duckdb.DuckDBPyConnection,
    *,
    entity_type: str,
    amount: Decimal,
    currency: str = "VND",
    amount_basis: str = "GROSS",
) -> str:
    """
    Trả về level cần duyệt dựa trên amount và threshold config.
    Returns: AUTO | ACCOUNTANT | CHIEF_ACCOUNTANT | CFO
    """
    normalized_entity = entity_type.upper()
    comparable_amount = governance_service.get_approval_amount_basis(
        normalized_entity,
        amount,
        amount_basis=amount_basis,
    )
    if currency.upper() != "VND":
        comparable_amount = governance_service.convert_amount_to_vnd_equivalent(
            conn,
            amount=comparable_amount,
            currency=currency,
        )

    row = conn.execute(
        """
        SELECT auto_approve_limit, accountant_limit, chief_accountant_limit, cfo_required_above
        FROM approval_thresholds
        WHERE entity_type = ? AND currency = 'VND'
        LIMIT 1
        """,
        [normalized_entity],
    ).fetchone()

    if row is None:
        # Fallback: không có config → yêu cầu ACCOUNTANT
        return "ACCOUNTANT"

    auto_limit, accountant_limit, chief_limit, cfo_limit = (
        Decimal(str(row[0])), Decimal(str(row[1])),
        Decimal(str(row[2])), Decimal(str(row[3])),
    )

    if comparable_amount >= cfo_limit:
        return "CFO"
    if comparable_amount >= chief_limit:
        return "CHIEF_ACCOUNTANT"
    if comparable_amount > auto_limit:
        return "ACCOUNTANT"
    return "AUTO"


def get_tolerance(
    conn: duckdb.DuckDBPyConnection,
    *,
    bank_code: str | None = None,
    channel: str | None = None,
    currency: str | None = None,
) -> tuple[Decimal, int]:
    """
    Trả về (tolerance_pct, date_tolerance_days) theo độ ưu tiên:
    bank_code + channel + currency > bank_code + currency > channel + currency > bank_code > currency > global.
    """
    # Thử các tổ hợp từ cụ thể → tổng quát
    candidates = [
        (bank_code, channel, currency),
        (bank_code, None, currency),
        (None, channel, currency),
        (bank_code, None, None),
        (None, None, currency),
        (None, None, None),
    ]
    for bc, ch, cy in candidates:
        row = conn.execute(
            """
            SELECT tolerance_pct, date_tolerance_days
            FROM recon_tolerance_config
            WHERE (bank_code IS NOT DISTINCT FROM ?)
              AND (channel IS NOT DISTINCT FROM ?)
              AND (currency IS NOT DISTINCT FROM ?)
            LIMIT 1
            """,
            [bc, ch, cy],
        ).fetchone()
        if row is not None:
            return Decimal(str(row[0])), int(row[1])

    return Decimal("0.005"), 3  # global fallback
