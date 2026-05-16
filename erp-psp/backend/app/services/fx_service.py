"""FX Revaluation Service — cuối kỳ kế toán.

Logic:
1. Lấy tất cả tài khoản ngoại tệ (USD, USDT, EUR, ...) có số dư khác 0
2. Lấy FX rate cuối ngày cho từng currency (ưu tiên SBV, fallback MANUAL)
3. Tính unrealized gain/loss = (closing_rate - holding_rate) × số dư ngoại tệ
4. Tạo DRAFT journal entry:
   - Nếu gain: Dr 831 (Unrealized FX) / Cr 512 (FX Revenue)
   - Nếu loss: Dr 635 (FX Loss)       / Cr 831
5. Lưu fx_revaluation_runs record
6. Trả về JournalEntry DRAFT — cần approve trước khi POSTED
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import duckdb

from app.schemas.ledger import JournalEntryCreate, JournalLineCreate
from app.services import audit_service
from app.services.ledger_service import create_draft


@dataclass
class RevaluationLine:
    account_code: str
    account_name: str
    currency: str
    foreign_balance: Decimal
    holding_rate: Decimal       # rate khi nhập sổ
    closing_rate: Decimal       # rate cuối kỳ
    vnd_old: Decimal
    vnd_new: Decimal
    unrealized_pnl: Decimal     # + = gain, - = loss


@dataclass
class RevaluationResult:
    run_id: UUID
    period_name: str
    as_of_date: date
    lines: list[RevaluationLine]
    total_gain: Decimal
    total_loss: Decimal
    net_pnl: Decimal
    journal_entry_id: UUID | None
    skipped_reason: str | None = None


# ── PUBLIC API ────────────────────────────────────────────────────────────────

def run_fx_revaluation(
    conn: duckdb.DuckDBPyConnection,
    *,
    period_name: str,
    as_of_date: date,
    created_by: str,
) -> RevaluationResult:
    """
    Chạy FX revaluation cho một kỳ kế toán.
    Trả về RevaluationResult với DRAFT journal entry.
    """
    run_id = uuid4()

    # Kiểm tra đã chạy revaluation cho kỳ này chưa
    existing = conn.execute(
        "SELECT id FROM fx_revaluation_runs WHERE period_name = ? LIMIT 1",
        [period_name],
    ).fetchone()
    if existing is not None:
        raise ValueError(f"Đã có FX revaluation cho kỳ {period_name}. Không thể chạy lại.")

    def _record_and_return(skipped_reason: str) -> RevaluationResult:
        """Always record the run so the period cannot be re-run."""
        conn.execute(
            """
            INSERT INTO fx_revaluation_runs (
                id, period_name, run_date, total_gain_vnd, total_loss_vnd,
                net_pnl_vnd, journal_entry_id, run_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [str(run_id), period_name, as_of_date, 0, 0, 0, None,
             created_by, datetime.now(timezone.utc)],
        )
        audit_service.log(
            conn, entity_type="fx_revaluation", entity_id=str(run_id),
            action="SKIP", performed_by=created_by,
            reason=f"FX revaluation kỳ {period_name}: {skipped_reason}",
        )
        return RevaluationResult(
            run_id=run_id, period_name=period_name, as_of_date=as_of_date,
            lines=[], total_gain=Decimal("0"), total_loss=Decimal("0"),
            net_pnl=Decimal("0"), journal_entry_id=None,
            skipped_reason=skipped_reason,
        )

    # Bước 1: Lấy FX rates cuối ngày
    rates = _get_closing_rates(conn, as_of_date)
    if not rates:
        return _record_and_return("Không có FX rate nào cho ngày này")

    # Bước 2: Lấy số dư ngoại tệ từ journal lines
    reval_lines = _compute_revaluation_lines(conn, as_of_date, rates)
    if not reval_lines:
        return _record_and_return("Không có số dư ngoại tệ cần revaluation")

    total_gain = sum(ln.unrealized_pnl for ln in reval_lines if ln.unrealized_pnl > 0)
    total_loss = sum(-ln.unrealized_pnl for ln in reval_lines if ln.unrealized_pnl < 0)
    net_pnl = total_gain - total_loss

    # Bước 3: Tạo DRAFT journal entry
    je_id: UUID | None = None
    try:
        je_id = _create_revaluation_draft(
            conn, reval_lines, net_pnl,
            as_of_date=as_of_date,
            period_name=period_name,
            run_id=run_id,
            created_by=created_by,
        )
    except Exception as exc:
        print(f"[FX] Lỗi tạo journal entry revaluation: {exc}", file=sys.stderr)

    # Bước 4: Lưu fx_revaluation_runs
    conn.execute(
        """
        INSERT INTO fx_revaluation_runs (
            id, period_name, run_date, total_gain_vnd, total_loss_vnd,
            net_pnl_vnd, journal_entry_id, run_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            str(run_id), period_name, as_of_date,
            float(total_gain), float(total_loss), float(net_pnl),
            str(je_id) if je_id else None,
            created_by, datetime.now(timezone.utc),
        ],
    )

    audit_service.log(
        conn,
        entity_type="fx_revaluation",
        entity_id=str(run_id),
        action="CREATE",
        performed_by=created_by,
        field_name="net_pnl_vnd",
        new_value=str(net_pnl),
        reason=f"FX revaluation kỳ {period_name} tính đến {as_of_date}",
    )

    return RevaluationResult(
        run_id=run_id,
        period_name=period_name,
        as_of_date=as_of_date,
        lines=reval_lines,
        total_gain=total_gain,
        total_loss=total_loss,
        net_pnl=net_pnl,
        journal_entry_id=je_id,
    )


def get_fx_rate(
    conn: duckdb.DuckDBPyConnection,
    *,
    from_currency: str,
    to_currency: str = "VND",
    as_of: date | None = None,
) -> Decimal | None:
    """Lấy FX rate gần nhất cho cặp currency."""
    params: list = [from_currency, to_currency]
    date_filter = ""
    if as_of:
        date_filter = "AND rate_date <= ?"
        params.append(as_of)

    row = conn.execute(
        f"""
        SELECT rate FROM fx_rates
        WHERE from_currency = ? AND to_currency = ?
        {date_filter}
        ORDER BY rate_date DESC, created_at DESC
        LIMIT 1
        """,
        params,
    ).fetchone()
    return Decimal(str(row[0])) if row else None


def upsert_fx_rate(
    conn: duckdb.DuckDBPyConnection,
    *,
    rate_date: date,
    from_currency: str,
    to_currency: str,
    rate: Decimal,
    source: str,
    updated_by: str,
) -> dict:
    """Thêm hoặc cập nhật FX rate."""
    now = datetime.now(timezone.utc)

    existing = conn.execute(
        "SELECT id FROM fx_rates WHERE rate_date = ? AND from_currency = ? AND to_currency = ? AND source = ?",
        [rate_date, from_currency, to_currency, source],
    ).fetchone()

    if existing:
        conn.execute(
            "UPDATE fx_rates SET rate = ?, created_at = ? WHERE id = ?",
            [float(rate), now, existing[0]],
        )
        rate_id = existing[0]
    else:
        rate_id = str(uuid4())
        conn.execute(
            "INSERT INTO fx_rates (id, rate_date, from_currency, to_currency, rate, source, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [rate_id, rate_date, from_currency, to_currency, float(rate), source, now],
        )

    audit_service.log(
        conn,
        entity_type="fx_rate",
        entity_id=rate_id,
        action="UPDATE" if existing else "CREATE",
        performed_by=updated_by,
        field_name="rate",
        new_value=f"{from_currency}/{to_currency} = {rate} ({source})",
    )

    return {"id": rate_id, "rate_date": str(rate_date), "from_currency": from_currency,
            "to_currency": to_currency, "rate": float(rate), "source": source}


# ── PRIVATE HELPERS ───────────────────────────────────────────────────────────

def _get_closing_rates(conn: duckdb.DuckDBPyConnection, as_of: date) -> dict[str, Decimal]:
    """Lấy rate mới nhất (≤ as_of) cho mỗi cặp currency → VND."""
    rows = conn.execute(
        """
        SELECT DISTINCT ON (from_currency)
            from_currency, rate
        FROM fx_rates
        WHERE to_currency = 'VND'
          AND rate_date <= ?
        ORDER BY from_currency, rate_date DESC, created_at DESC
        """,
        [as_of],
    ).fetchall()
    # DuckDB có thể không support DISTINCT ON — fallback
    if not rows:
        rows = conn.execute(
            """
            SELECT from_currency, rate
            FROM (
                SELECT from_currency, rate,
                       ROW_NUMBER() OVER (PARTITION BY from_currency ORDER BY rate_date DESC, created_at DESC) AS rn
                FROM fx_rates
                WHERE to_currency = 'VND' AND rate_date <= ?
            ) t WHERE rn = 1
            """,
            [as_of],
        ).fetchall()
    return {r[0]: Decimal(str(r[1])) for r in rows}


def _compute_revaluation_lines(
    conn: duckdb.DuckDBPyConnection,
    as_of: date,
    rates: dict[str, Decimal],
) -> list[RevaluationLine]:
    """
    Tính số dư ngoại tệ theo từng tài khoản bằng cách tổng hợp journal lines.
    Chỉ xét tài khoản ASSET/LIABILITY có currency ≠ VND.
    """
    rows = conn.execute(
        """
        SELECT
            a.code,
            a.name,
            jl.currency,
            SUM(jl.debit - jl.credit)  AS net_foreign,
            AVG(jl.exchange_rate)       AS avg_rate
        FROM journal_lines jl
        JOIN accounts a ON a.id = jl.account_id
        JOIN journal_entries je ON je.id = jl.entry_id
        WHERE je.status = 'POSTED'
          AND je.entry_date <= ?
          AND jl.currency != 'VND'
          AND a.account_type IN ('ASSET', 'LIABILITY')
          AND jl.currency IN (SELECT DISTINCT from_currency FROM fx_rates WHERE to_currency = 'VND')
        GROUP BY a.code, a.name, jl.currency
        HAVING SUM(jl.debit - jl.credit) != 0
        """,
        [as_of],
    ).fetchall()

    lines: list[RevaluationLine] = []
    for code, name, currency, net_foreign, avg_rate in rows:
        closing_rate = rates.get(currency)
        if closing_rate is None:
            continue

        foreign_balance = Decimal(str(net_foreign))
        holding_rate = Decimal(str(avg_rate)) if avg_rate else Decimal("1")
        vnd_old = foreign_balance * holding_rate
        vnd_new = foreign_balance * closing_rate
        unrealized_pnl = vnd_new - vnd_old

        if unrealized_pnl == 0:
            continue

        lines.append(RevaluationLine(
            account_code=code,
            account_name=name,
            currency=currency,
            foreign_balance=foreign_balance,
            holding_rate=holding_rate,
            closing_rate=closing_rate,
            vnd_old=vnd_old,
            vnd_new=vnd_new,
            unrealized_pnl=unrealized_pnl,
        ))

    return lines


def _create_revaluation_draft(
    conn: duckdb.DuckDBPyConnection,
    reval_lines: list[RevaluationLine],
    net_pnl: Decimal,
    *,
    as_of_date: date,
    period_name: str,
    run_id: UUID,
    created_by: str,
) -> UUID:
    """Tạo DRAFT journal entry cho FX revaluation."""
    # Lấy account IDs cần thiết
    def get_account_id(code: str) -> str:
        row = conn.execute("SELECT id FROM accounts WHERE code = ?", [code]).fetchone()
        if row is None:
            raise ValueError(f"Account {code} không tồn tại trong chart of accounts")
        return str(row[0])

    account_831 = get_account_id("831")   # Unrealized FX Gain/Loss
    account_512 = get_account_id("512")   # FX Revenue
    account_635 = get_account_id("635")   # FX Loss

    journal_lines: list[JournalLineCreate] = []

    # Từng dòng revaluation — adjust account balance sang rate mới
    for ln in reval_lines:
        acct_id_row = conn.execute("SELECT id FROM accounts WHERE code = ?", [ln.account_code]).fetchone()
        if not acct_id_row:
            continue
        acct_id = str(acct_id_row[0])

        delta = ln.unrealized_pnl
        if delta > 0:
            # Gain: Dr tài khoản tài sản (tăng giá trị), Cr 831
            journal_lines.append(JournalLineCreate(
                account_id=acct_id, debit=delta, credit=Decimal("0"),
                currency="VND", exchange_rate=Decimal("1"),
                memo=f"FX reval gain {ln.currency} @ {ln.closing_rate}",
            ))
        else:
            # Loss: Dr 831, Cr tài khoản (giảm giá trị)
            journal_lines.append(JournalLineCreate(
                account_id=acct_id, debit=Decimal("0"), credit=-delta,
                currency="VND", exchange_rate=Decimal("1"),
                memo=f"FX reval loss {ln.currency} @ {ln.closing_rate}",
            ))

    # Offset vào PnL account
    if net_pnl > 0:
        # Net gain → Cr 512 (FX Revenue)
        journal_lines.append(JournalLineCreate(
            account_id=account_512, debit=Decimal("0"), credit=net_pnl,
            currency="VND", exchange_rate=Decimal("1"),
            memo=f"FX revaluation net gain kỳ {period_name}",
        ))
        journal_lines.append(JournalLineCreate(
            account_id=account_831, debit=net_pnl, credit=Decimal("0"),
            currency="VND", exchange_rate=Decimal("1"),
            memo=f"Unrealized FX contra {period_name}",
        ))
    else:
        # Net loss → Dr 635 (FX Loss)
        loss_amt = -net_pnl
        journal_lines.append(JournalLineCreate(
            account_id=account_635, debit=loss_amt, credit=Decimal("0"),
            currency="VND", exchange_rate=Decimal("1"),
            memo=f"FX revaluation net loss kỳ {period_name}",
        ))
        journal_lines.append(JournalLineCreate(
            account_id=account_831, debit=Decimal("0"), credit=loss_amt,
            currency="VND", exchange_rate=Decimal("1"),
            memo=f"Unrealized FX contra {period_name}",
        ))

    entry_data = JournalEntryCreate(
        entry_date=as_of_date,
        reference=f"FX-REVAL-{period_name}-{run_id!s:.8}",
        description=f"FX Revaluation cuối kỳ {period_name} — net PnL: {net_pnl:,.0f} VND",
        created_by=created_by,
        lines=journal_lines,
    )

    entry = create_draft(conn, entry_data, created_by=created_by)
    return entry.id
