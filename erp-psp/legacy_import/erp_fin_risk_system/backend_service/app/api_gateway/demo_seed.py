import argparse
import json
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from uuid import uuid4

import duckdb
import polars as pl

from .services.schema_manager import SchemaManager
from .services.scoring_service import ScoringService
from ..core.config import Settings
from ..core.duckdb_manager import transaction


@dataclass(frozen=True)
class SeedConfig:
    db_path: str
    rows: int
    cross_bank_ratio: float
    laundering_ratio: float
    days: int
    seed: int
    accounts_csv: Optional[str]
    replace_existing: bool


def _load_accounts(path: Path, max_accounts: int, seed: int) -> pl.DataFrame:
    df = pl.read_csv(path)
    rename_map = {}
    for column in df.columns:
        normalized = column.strip().lower().replace(" ", "_").replace("-", "_")
        rename_map[column] = normalized
    df = df.rename(rename_map)
    df = df.select(["account_number", "bank_id", "bank_name", "entity_id", "entity_name"])
    df = df.with_columns(
        [pl.col("account_number").cast(pl.Utf8), pl.col("bank_id").cast(pl.Utf8)]
    )
    df = df.drop_nulls(["account_number", "bank_id"])
    if df.height > max_accounts:
        df = df.sample(n=max_accounts, with_replacement=False, seed=seed)
    return df


def _build_bank_index(
    df: pl.DataFrame,
) -> Tuple[List[str], List[str], List[str], Dict[str, List[Tuple[str, str]]]]:
    account_numbers = df["account_number"].to_list()
    bank_ids = df["bank_id"].to_list()
    bank_names = df["bank_name"].to_list()

    bank_accounts: Dict[str, List[Tuple[str, str]]] = {}
    for account, bank_id, bank_name in zip(account_numbers, bank_ids, bank_names):
        bank_label = bank_name if bank_name not in (None, "") else str(bank_id)
        bank_accounts.setdefault(str(bank_id), []).append((str(account), bank_label))

    banks = list(bank_accounts.keys())
    return account_numbers, bank_ids, bank_names, bank_accounts


def _pick_receiver(
    rng: random.Random,
    bank_id: str,
    sender_account: str,
    cross_bank: bool,
    banks: List[str],
    bank_accounts: Dict[str, List[Tuple[str, str]]],
) -> Tuple[str, str, str]:
    if cross_bank and len(banks) > 1:
        receiver_bank = rng.choice(banks)
        while receiver_bank == bank_id:
            receiver_bank = rng.choice(banks)
    else:
        receiver_bank = bank_id

    candidates = bank_accounts[receiver_bank]
    receiver_account, receiver_bank_name = rng.choice(candidates)
    if receiver_account == sender_account and len(candidates) > 1:
        receiver_account, receiver_bank_name = rng.choice(candidates)
    return receiver_bank, receiver_bank_name, receiver_account


def _sample_amount(rng: random.Random) -> float:
    p = rng.random()
    if p < 0.02:
        # ~2% very large — ensures the >1M anomaly scoring path is exercised in demos
        base = rng.uniform(1_000_001.0, 5_000_000.0)
    elif p < 0.12:
        base = rng.expovariate(1 / 20_000)
    else:
        base = rng.expovariate(1 / 2_000)
    return round(max(5.0, base), 2)


def _sample_currency(rng: random.Random) -> str:
    return rng.choices(["USD", "VND", "EUR"], weights=[0.7, 0.2, 0.1], k=1)[0]


def _sample_reference(rng: random.Random) -> Optional[str]:
    if rng.random() < 0.1:
        return None
    prefix = rng.choice(["INV", "PAY", "TRF", "SAL", "REF"])
    return f"{prefix}-{rng.randint(100000, 999999)}"


def generate_demo_transactions(config: SeedConfig) -> Tuple[pl.DataFrame, pl.DataFrame]:
    rng = random.Random(config.seed)

    base_dir = Path(__file__).resolve().parents[3]
    accounts_path = Path(config.accounts_csv) if config.accounts_csv else base_dir / "data" / "HI-Large_accounts.csv"
    if not accounts_path.exists():
        raise FileNotFoundError(f"Accounts CSV not found: {accounts_path}")

    max_accounts = max(50_000, min(250_000, config.rows * 2))
    accounts_df = _load_accounts(accounts_path, max_accounts, config.seed)
    account_numbers, bank_ids, bank_names, bank_accounts = _build_bank_index(accounts_df)
    banks = list(bank_accounts.keys())

    start_ts = datetime.utcnow() - timedelta(days=config.days)
    total_seconds = config.days * 24 * 3600

    tx_id: List[str] = []
    created_at: List[datetime] = []
    event_ts: List[datetime] = []
    sender_account: List[str] = []
    receiver_account: List[str] = []
    amount: List[float] = []
    currency: List[str] = []
    reference: List[Optional[str]] = []
    raw_payload_json: List[str] = []
    status: List[str] = []
    is_deleted: List[bool] = []
    deleted_at: List[Optional[datetime]] = []

    score_tx_id: List[str] = []
    scored_at: List[datetime] = []
    aml_score: List[int] = []
    anomaly_score: List[int] = []
    risk_level: List[str] = []
    oracle_flag: List[Optional[bool]] = []
    reasons_json: List[str] = []

    scoring_service = ScoringService()

    for _ in range(config.rows):
        idx = rng.randrange(len(account_numbers))
        sender_acc = str(account_numbers[idx])
        sender_bank_id = str(bank_ids[idx])
        sender_bank_name = bank_names[idx] if bank_names[idx] not in (None, "") else sender_bank_id

        cross_bank = rng.random() < config.cross_bank_ratio
        receiver_bank_id, receiver_bank_name, receiver_acc = _pick_receiver(
            rng,
            sender_bank_id,
            sender_acc,
            cross_bank,
            banks,
            bank_accounts,
        )

        amt = _sample_amount(rng)
        curr = _sample_currency(rng)
        ref = _sample_reference(rng)
        evt = start_ts + timedelta(seconds=rng.randint(0, total_seconds))
        created = evt + timedelta(seconds=rng.randint(0, 3600))

        oracle = rng.random() < config.laundering_ratio
        if amt > 100000 and cross_bank and rng.random() < 0.4:
            oracle = True

        payload = {
            "event_ts": evt.isoformat(),
            "sender_account": sender_acc,
            "receiver_account": receiver_acc,
            "amount": amt,
            "currency": curr,
            "reference": ref,
            "raw_payload": {
                "demo": True,
                "sender_bank": sender_bank_name,
                "receiver_bank": receiver_bank_name,
                "cross_bank": cross_bank,
            },
            "is_laundering_oracle": oracle,
        }

        score = scoring_service.score(payload)
        risk = score.get("risk_level")
        tx_status = "NEEDS_REVIEW" if risk in {"MEDIUM", "HIGH", "CRITICAL"} else "SCORED"

        uid = uuid4().hex
        tx_id.append(uid)
        created_at.append(created)
        event_ts.append(evt)
        sender_account.append(sender_acc)
        receiver_account.append(receiver_acc)
        amount.append(amt)
        currency.append(curr)
        reference.append(ref)
        raw_payload_json.append(json.dumps(payload.get("raw_payload")))
        status.append(tx_status)
        is_deleted.append(False)
        deleted_at.append(None)

        score_tx_id.append(uid)
        scored_at.append(score.get("scored_at"))
        aml_score.append(int(score.get("aml_score_0_100")))
        anomaly_score.append(int(score.get("anomaly_score_0_100")))
        risk_level.append(risk)
        oracle_flag.append(score.get("is_laundering_oracle"))
        reasons_json.append(json.dumps(score.get("reasons")))

    tx_df = pl.DataFrame(
        {
            "id": tx_id,
            "created_at": created_at,
            "event_ts": event_ts,
            "sender_account": sender_account,
            "receiver_account": receiver_account,
            "amount": amount,
            "currency": currency,
            "reference": reference,
            "raw_payload_json": raw_payload_json,
            "status": status,
            "is_deleted": is_deleted,
            "deleted_at": deleted_at,
        }
    )

    score_df = pl.DataFrame(
        {
            "tx_id": score_tx_id,
            "scored_at": scored_at,
            "aml_score_0_100": aml_score,
            "anomaly_score_0_100": anomaly_score,
            "risk_level": risk_level,
            "is_laundering_oracle": oracle_flag,
            "reasons_json": reasons_json,
        }
    )

    return tx_df, score_df


def seed_demo_data(config: SeedConfig) -> None:
    schema_manager = SchemaManager()
    conn = duckdb.connect(config.db_path)
    try:
        schema_manager.ensure_schema(conn)
        tx_df, score_df = generate_demo_transactions(config)
        conn.register("tx_df", tx_df.to_arrow())
        conn.register("score_df", score_df.to_arrow())

        with transaction(conn):
            if config.replace_existing:
                conn.execute("DELETE FROM risk_scores")
                conn.execute("DELETE FROM transactions")
            conn.execute(
                """
                INSERT INTO transactions (
                    id, created_at, event_ts, sender_account, receiver_account, amount,
                    currency, reference, raw_payload_json, status, is_deleted, deleted_at
                )
                SELECT id, created_at, event_ts, sender_account, receiver_account, amount,
                       currency, reference, raw_payload_json, status, is_deleted, deleted_at
                FROM tx_df
                """
            )
            conn.execute(
                """
                INSERT INTO risk_scores (
                    tx_id, scored_at, aml_score_0_100, anomaly_score_0_100, risk_level,
                    is_laundering_oracle, reasons_json
                )
                SELECT tx_id, scored_at, aml_score_0_100, anomaly_score_0_100, risk_level,
                       is_laundering_oracle, reasons_json
                FROM score_df
                """
            )
    finally:
        conn.close()


def _parse_args() -> SeedConfig:
    parser = argparse.ArgumentParser(description="Seed demo transactions for the API UI")
    parser.add_argument("--db-path", type=str, default=None)
    parser.add_argument("--rows", type=int, default=50_000)
    parser.add_argument("--cross", type=float, default=0.2)
    parser.add_argument("--laundering", type=float, default=0.01)
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--accounts", type=str, default=None)
    parser.add_argument("--append", action="store_true")
    args = parser.parse_args()
    settings = Settings()

    return SeedConfig(
        db_path=args.db_path or settings.demo_duckdb_path,
        rows=args.rows,
        cross_bank_ratio=args.cross,
        laundering_ratio=args.laundering,
        days=args.days,
        seed=args.seed,
        accounts_csv=args.accounts,
        replace_existing=not args.append,
    )


def main() -> None:
    config = _parse_args()
    seed_demo_data(config)
    mode = "appended" if not config.replace_existing else "replaced"
    print(f"demo_seed_complete rows={config.rows} mode={mode}")


if __name__ == "__main__":
    main()
