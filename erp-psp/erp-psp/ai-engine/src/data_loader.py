from __future__ import annotations

from pathlib import Path

import polars as pl


IBM_COLUMN_MAP = {
    "Timestamp": "timestamp",
    "From Bank": "from_bank",
    "Account": "account",
    "To Bank": "to_bank",
    "Account.1": "account_1",
    "Amount Received": "amount_received",
    "Receiving Currency": "receiving_currency",
    "Amount Paid": "amount_paid",
    "Payment Currency": "payment_currency",
    "Payment Format": "payment_format",
    "Is Laundering": "is_laundering",
}


def load_ibm_aml(path: str) -> pl.DataFrame:
    source = Path(path)
    if source.suffix.lower() != ".parquet":
        raise ValueError("The v4 IBM AML pipeline expects Parquet input. Convert CSV with scripts/convert_to_parquet.py first.")

    df = pl.read_parquet(source)
    rename_map = {source: target for source, target in IBM_COLUMN_MAP.items() if source in df.columns}
    df = df.rename(rename_map)
    if "timestamp" in df.columns:
        df = df.with_columns(pl.col("timestamp").cast(pl.Datetime, strict=False))
    if "amount_paid" in df.columns:
        df = df.with_columns(pl.col("amount_paid").cast(pl.Float64, strict=False))
        df = df.filter(pl.col("amount_paid").is_not_null())
    if "amount_received" in df.columns:
        df = df.with_columns(pl.col("amount_received").cast(pl.Float64, strict=False))
    if "is_laundering" in df.columns:
        df = df.with_columns(pl.col("is_laundering").cast(pl.Float64, strict=False))

    fraud_rate = 0.0
    if "is_laundering" in df.columns and not df.is_empty():
        fraud_rate = float(df.select(pl.col("is_laundering").mean()).item())

    print(f"Loaded {len(df)} rows, fraud rate: {fraud_rate:.4f}")
    return df
