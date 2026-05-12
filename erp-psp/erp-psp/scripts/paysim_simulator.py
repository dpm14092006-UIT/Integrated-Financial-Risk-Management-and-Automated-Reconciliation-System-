from __future__ import annotations

import csv
import hashlib
import json
import random
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import duckdb

from app.db.connection import connect
from app.db.migrations import create_all_tables


BASE_DATE = datetime(2024, 1, 1, tzinfo=timezone.utc)
TYPE_CHANNEL = {"TRANSFER": "FIAT", "PAYMENT": "EWALLET", "DEBIT": "CRYPTO"}


@dataclass(frozen=True)
class Transaction:
    id: UUID
    txn_ref: str
    txn_date: datetime
    amount: Decimal
    currency: str
    channel: str
    direction: str
    counterparty_bank: str
    counterparty_account: str
    raw_payload: dict


def simulate_psp_transactions(
    paysim_path: str,
    n: int = 1000,
    lag_range: tuple = (1, 3),
    noise_ratio: float = 0.05,
    seed: int = 42,
    conn: duckdb.DuckDBPyConnection | None = None,
) -> list[Transaction]:
    rng = random.Random(seed)
    connection = conn or connect(str(ROOT / "data" / "erp.duckdb"))
    create_all_tables(connection)
    rows = _load_or_generate_paysim(paysim_path, n, rng)
    selected = rows[:n]
    transactions: list[Transaction] = []

    for index, row in enumerate(selected, start=1):
        txn_id = uuid4()
        statement_id = uuid4()
        amount = Decimal(str(row["amount"])).quantize(Decimal("0.01"))
        txn_date = BASE_DATE + timedelta(seconds=int(row["step"]) * 3600)
        channel = TYPE_CHANNEL.get(row["type"], "FIAT")
        account_hash = hashlib.sha256(row["nameOrig"].encode("utf-8")).hexdigest()[:16]
        raw_payload = {"source": "paysim", "is_simulated_fraud": bool(int(row["isFraud"]))}
        txn_ref = f"PSIM-{seed}-{index:06d}"
        bank_code = "VCB" if channel != "CRYPTO" else "BINANCE"
        currency = "VND" if bank_code == "VCB" else "USDT"
        stmt_amount = amount
        if rng.random() < noise_ratio:
            stmt_amount = (amount * Decimal(str(rng.uniform(0.997, 1.003)))).quantize(Decimal("0.01"))
        statement_date = (txn_date + timedelta(days=rng.randint(lag_range[0], lag_range[1]))).date()

        connection.execute(
            """
            INSERT INTO transactions (
                id, txn_ref, txn_date, amount, currency, channel, direction,
                counterparty_bank, counterparty_account, status, raw_payload, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'INBOUND', ?, ?, 'POSTED', ?, ?)
            """,
            [
                txn_id,
                txn_ref,
                txn_date,
                amount,
                currency,
                channel,
                bank_code,
                account_hash,
                json.dumps(raw_payload),
                datetime.now(timezone.utc),
            ],
        )
        connection.execute(
            """
            INSERT INTO bank_statements (
                id, statement_ref, bank_code, txn_date, amount, currency,
                description, matched_status, imported_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
            """,
            [
                statement_id,
                f"STMT-{txn_ref}",
                bank_code,
                statement_date,
                stmt_amount,
                currency,
                f"PAYMENT {txn_ref}",
                datetime.now(timezone.utc),
            ],
        )
        transactions.append(
            Transaction(
                id=txn_id,
                txn_ref=txn_ref,
                txn_date=txn_date,
                amount=amount,
                currency=currency,
                channel=channel,
                direction="INBOUND",
                counterparty_bank=bank_code,
                counterparty_account=account_hash,
                raw_payload=raw_payload,
            )
        )

    return transactions


def _load_or_generate_paysim(path: str, n: int, rng: random.Random) -> list[dict[str, str]]:
    file_path = Path(path)
    if file_path.exists():
        with file_path.open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))
    return _generate_synthetic_paysim(n, rng)


def _generate_synthetic_paysim(n: int, rng: random.Random) -> list[dict[str, str]]:
    rows = []
    types = ["TRANSFER", "PAYMENT", "DEBIT"]
    for index in range(n):
        amount = round(rng.uniform(100_000, 80_000_000), 2)
        rows.append(
            {
                "step": str(index % 240),
                "type": rng.choice(types),
                "amount": str(amount),
                "nameOrig": f"C{rng.randint(10_000, 99_999)}",
                "oldbalanceOrg": "0",
                "newbalanceOrig": "0",
                "nameDest": f"M{rng.randint(10_000, 99_999)}",
                "oldbalanceDest": "0",
                "newbalanceDest": "0",
                "isFraud": "1" if rng.random() < 0.03 else "0",
                "isFlaggedFraud": "0",
            }
        )
    return rows


if __name__ == "__main__":
    txns = simulate_psp_transactions(str(ROOT / "data" / "paysim.csv"), n=100, seed=42)
    print(f"Inserted {len(txns)} simulated PSP transactions")
