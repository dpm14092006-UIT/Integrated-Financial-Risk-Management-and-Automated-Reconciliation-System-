"""
prepare_ibm_dataset.py (v4 - HI-Large, Polars + Parquet)
─────────────────────────────────────────────────────────
Prepare IBM AML HI-Large from Parquet, not CSV.

Design notes:
  * Input is scanned with Polars lazy Parquet APIs (`pl.scan_parquet`)
  * Sampling happens before collection, so we do not load 180M rows into RAM
  * Splits are chronological 70/15/15
  * Sender/receiver/pair aggregates are fit on train only, then applied to all
    splits to avoid target leakage

Usage:
  cd erp-psp
  .venv/bin/python ai-engine/scripts/prepare_ibm_dataset.py --sample 500000
"""

from __future__ import annotations

import argparse
import gc
import math
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = ROOT.parent
DEFAULT_SOURCE = PROJECT_ROOT / "data" / "HI-Large_Trans.parquet"
DEFAULT_OUT = ROOT / "data"

CRYPTO_FORMATS = ["Bitcoin", "Crypto"]
HIGH_RISK_CURRENCIES = ["Bitcoin", "Ethereum", "USDT", "XMR"]

COLUMN_MAP = {
    "Timestamp": "timestamp",
    "From Bank": "from_bank",
    "Account": "from_account",
    "To Bank": "to_bank",
    "Account.1": "to_account",
    "Account_1": "to_account",
    "Account_duplicated_0": "to_account",
    "Amount Received": "amount_received",
    "Receiving Currency": "receiving_currency",
    "Amount Paid": "amount_paid",
    "Payment Currency": "payment_currency",
    "Payment Format": "payment_format",
    "Is Laundering": "is_laundering",
    "Is_Laundering": "is_laundering",
}

RAW_COLS = [
    "timestamp",
    "from_bank",
    "from_account",
    "to_bank",
    "to_account",
    "amount_received",
    "receiving_currency",
    "amount_paid",
    "payment_currency",
    "payment_format",
    "is_laundering",
]

NUMERIC_FEATURES = [
    "amount_log_norm",
    "is_round_number",
    "high_risk_channel",
    "currency_risk",
    "is_cross_border",
    "has_fx_conversion",
    "fx_diff_ratio",
    "is_high_value",
    "sender_activity",
    "sender_avg_log",
    "sender_zscore",
    "receiver_activity",
    "bank_pair_freq",
    "txn_count_1h",
    "txn_count_24h",
    "fan_out_ratio",
    "circular_flag",
    "amount_percentile_bank",
]

FEATURE_COLS = [*NUMERIC_FEATURES, "is_laundering"]


def log_memory(stage: str) -> None:
    try:
        import psutil

        rss = psutil.Process().memory_info().rss / 1e9
        available = psutil.virtual_memory().available / 1e9
        print(f"  [{stage}] RSS={rss:.2f}GB | available={available:.2f}GB")
    except Exception:
        return


def _standardized_scan(path: Path) -> "pl.LazyFrame":
    import polars as pl

    lf = pl.scan_parquet(path)
    schema = lf.schema
    rename = {source: target for source, target in COLUMN_MAP.items() if source in schema}
    lf = lf.rename(rename)

    missing = [col for col in RAW_COLS if col not in lf.schema]
    if missing:
        raise ValueError(f"Missing required columns in {path}: {missing}")

    return lf.select(RAW_COLS).with_columns(
        [
            pl.col("timestamp").cast(pl.Datetime, strict=False),
            pl.col("from_bank").cast(pl.Utf8).fill_null(""),
            pl.col("to_bank").cast(pl.Utf8).fill_null(""),
            pl.col("from_account").cast(pl.Utf8).fill_null(""),
            pl.col("to_account").cast(pl.Utf8).fill_null(""),
            pl.col("amount_paid").cast(pl.Float64, strict=False).fill_null(0.0),
            pl.col("amount_received").cast(pl.Float64, strict=False).fill_null(0.0),
            pl.col("payment_currency").cast(pl.Utf8).fill_null(""),
            pl.col("receiving_currency").cast(pl.Utf8).fill_null(""),
            pl.col("payment_format").cast(pl.Utf8).fill_null(""),
            pl.col("is_laundering").cast(pl.Int8, strict=False).fill_null(0),
        ]
    )


def _dataset_summary(lf: "pl.LazyFrame") -> tuple[int, int]:
    import polars as pl

    summary = lf.select(
        pl.len().alias("rows"),
        pl.col("is_laundering").sum().alias("fraud"),
    ).collect(streaming=True)
    rows = int(summary["rows"][0])
    fraud = int(summary["fraud"][0])
    print(f"  Source rows: {rows:,}")
    print(f"  Source fraud: {fraud:,} ({fraud / rows:.3%})")
    return rows, fraud


def _time_distributed_collect(
    lf: "pl.LazyFrame",
    target_rows: int,
    source_rows: int,
    label: str,
    strategy: str,
) -> "pl.DataFrame":
    import polars as pl

    if target_rows <= 0:
        return pl.DataFrame(schema={col: dtype for col, dtype in lf.schema.items()})

    if target_rows >= source_rows:
        print(f"  Collecting all {label}: {source_rows:,} rows")
        return lf.collect(streaming=True)

    if strategy == "head":
        print(f"  Collecting {label}: target={target_rows:,}, strategy=head time-window")
        return lf.limit(target_rows).collect(streaming=True)

    stride = max(1, math.floor(source_rows / target_rows))
    print(
        f"  Collecting {label}: target={target_rows:,}, "
        f"source={source_rows:,}, stride={stride:,}"
    )
    return (
        lf.with_row_index("_sample_row_nr")
        .filter((pl.col("_sample_row_nr") % stride) == 0)
        .limit(target_rows)
        .drop("_sample_row_nr")
        .collect(streaming=True)
    )


def load_parquet_sample(
    path: Path,
    sample: int,
    all_fraud_min_sample: int,
    max_fraud_share: float,
    sample_strategy: str,
) -> "pl.DataFrame":
    import polars as pl

    print(f"\n[1/6] Scanning Parquet source: {path}")
    t0 = time.time()
    lf = _standardized_scan(path)
    total_rows, fraud_rows = _dataset_summary(lf)
    legit_rows = total_rows - fraud_rows

    if sample <= 0 or sample >= total_rows:
        print("  Sample covers full dataset; collecting all rows.")
        df = lf.collect(streaming=True)
    else:
        if sample >= all_fraud_min_sample:
            fraud_target = min(fraud_rows, sample)
        else:
            fraud_target = min(fraud_rows, max(1, int(sample * max_fraud_share)))
        legit_target = max(0, sample - fraud_target)

        print(f"\n  Requested sample: {sample:,}")
        print(f"  Fraud target: {fraud_target:,}")
        print(f"  Legit target: {legit_target:,}")

        fraud_df = _time_distributed_collect(
            lf.filter(pl.col("is_laundering") == 1),
            fraud_target,
            fraud_rows,
            "fraud",
            sample_strategy,
        )
        legit_df = _time_distributed_collect(
            lf.filter(pl.col("is_laundering") == 0),
            legit_target,
            legit_rows,
            "legit",
            sample_strategy,
        )
        df = pl.concat([fraud_df, legit_df], how="vertical_relaxed")

    df = df.sort("timestamp")
    fraud_n = int(df["is_laundering"].sum())
    print(f"  Loaded sample: {df.height:,} rows in {time.time() - t0:.1f}s")
    print(f"  Sample fraud: {fraud_n:,} ({fraud_n / max(df.height, 1):.3%})")
    log_memory("after sample collect")
    return df


def split_stratified_by_time(
    df: "pl.DataFrame",
    train_frac: float = 0.70,
    val_frac: float = 0.15,
) -> tuple["pl.DataFrame", "pl.DataFrame", "pl.DataFrame"]:
    import polars as pl

    print("\n[2/6] Stratified chronological split 70 / 15 / 15...")

    def _split_label(label_value: int) -> tuple["pl.DataFrame", "pl.DataFrame", "pl.DataFrame"]:
        part = df.filter(pl.col("is_laundering") == label_value).sort("timestamp")
        n = part.height
        n_train = int(n * train_frac)
        n_val = int(n * val_frac)
        return part.slice(0, n_train), part.slice(n_train, n_val), part.slice(n_train + n_val)

    tr_f, va_f, te_f = _split_label(1)
    tr_l, va_l, te_l = _split_label(0)

    train = pl.concat([tr_f, tr_l], how="vertical_relaxed").sort("timestamp")
    val = pl.concat([va_f, va_l], how="vertical_relaxed").sort("timestamp")
    test = pl.concat([te_f, te_l], how="vertical_relaxed").sort("timestamp")

    for name, split in [("Train", train), ("Val", val), ("Test", test)]:
        fraud = int(split["is_laundering"].sum()) if split.height else 0
        rate = fraud / split.height if split.height else 0.0
        print(f"  {name:5s}: {split.height:>10,} rows | fraud={fraud:,} ({rate:.3%})")
    return train, val, test


def _row_feature_frame(df: "pl.DataFrame", max_log: float, amount_95: float) -> "pl.DataFrame":
    import polars as pl

    max_log = max(max_log, 1e-9)
    return (
        df.with_columns(
            [
                pl.when(pl.col("amount_paid") > 0)
                .then(pl.col("amount_paid").log1p())
                .otherwise(0.0)
                .alias("_amount_log"),
            ]
        )
        .with_columns(
            [
                (pl.col("_amount_log") / max_log).cast(pl.Float32).alias("amount_log_norm"),
                (
                    ((pl.col("amount_paid") % 1000) == 0)
                    | ((pl.col("amount_paid") % 10000) == 0)
                )
                .fill_null(False)
                .cast(pl.Int8)
                .alias("is_round_number"),
                pl.col("payment_format")
                .is_in(CRYPTO_FORMATS)
                .cast(pl.Int8)
                .alias("high_risk_channel"),
                pl.col("payment_currency")
                .is_in(HIGH_RISK_CURRENCIES)
                .cast(pl.Int8)
                .alias("currency_risk"),
                (pl.col("from_bank") != pl.col("to_bank")).cast(pl.Int8).alias("is_cross_border"),
                (
                    (pl.col("amount_received") - pl.col("amount_paid")).abs()
                    > (pl.col("amount_paid") * 0.001)
                )
                .cast(pl.Int8)
                .alias("has_fx_conversion"),
                (
                    (pl.col("amount_received") - pl.col("amount_paid")).abs()
                    / (pl.col("amount_paid") + 1e-9)
                )
                .cast(pl.Float32)
                .fill_nan(0.0)
                .fill_null(0.0)
                .alias("fx_diff_ratio"),
                (pl.col("amount_paid") > amount_95).cast(pl.Int8).alias("is_high_value"),
            ]
        )
        .drop("_amount_log")
    )


def add_row_features(
    train: "pl.DataFrame",
    val: "pl.DataFrame",
    test: "pl.DataFrame",
) -> tuple["pl.DataFrame", "pl.DataFrame", "pl.DataFrame"]:
    import polars as pl

    print("\n[3/6] Row-level features with train-fitted scaling...")
    t0 = time.time()
    amount_log = train.select(
        pl.when(pl.col("amount_paid") > 0)
        .then(pl.col("amount_paid").log1p())
        .otherwise(0.0)
        .max()
        .alias("max_log")
    )["max_log"][0]
    max_log = float(amount_log or 1.0)
    amount_95 = float(train["amount_paid"].quantile(0.95) or 0.0)

    train = _row_feature_frame(train, max_log=max_log, amount_95=amount_95)
    val = _row_feature_frame(val, max_log=max_log, amount_95=amount_95)
    test = _row_feature_frame(test, max_log=max_log, amount_95=amount_95)
    print(f"  Done in {time.time() - t0:.1f}s | max_log={max_log:.4f}, amount_p95={amount_95:.2f}")
    return train, val, test


def build_train_stats(train: "pl.DataFrame") -> dict[str, "pl.DataFrame" | float]:
    import polars as pl

    global_mean = float(train["amount_paid"].mean() or 0.0)

    sender_stats = train.group_by("from_account").agg(
        [
            pl.len().cast(pl.Float32).alias("_sender_count"),
            pl.col("amount_paid").mean().alias("_sender_mean"),
            pl.col("amount_paid").std(ddof=0).fill_null(0.0).alias("_sender_std"),
            pl.col("to_account").n_unique().cast(pl.Float32).alias("_sender_unique_recipients"),
        ]
    )
    receiver_stats = train.group_by("to_account").agg(
        pl.len().cast(pl.Float32).alias("_receiver_count")
    )
    bank_pair_stats = train.group_by(["from_bank", "to_bank"]).agg(
        pl.len().cast(pl.Float32).alias("_bank_pair_count")
    )
    return {
        "global_mean": global_mean,
        "sender": sender_stats,
        "receiver": receiver_stats,
        "bank_pair": bank_pair_stats,
    }


def apply_train_stats(
    df: "pl.DataFrame",
    stats: dict[str, "pl.DataFrame" | float],
    split_name: str,
) -> "pl.DataFrame":
    import polars as pl

    t0 = time.time()
    global_mean = float(stats["global_mean"])
    df = (
        df.join(stats["sender"], on="from_account", how="left")
        .join(stats["receiver"], on="to_account", how="left")
        .join(stats["bank_pair"], on=["from_bank", "to_bank"], how="left")
    )
    df = df.with_columns(
        [
            pl.col("_sender_count").fill_null(0.0).log1p().alias("sender_activity"),
            pl.when(pl.col("_sender_mean").fill_null(global_mean) > 0)
            .then(pl.col("_sender_mean").fill_null(global_mean).log1p())
            .otherwise(0.0)
            .alias("sender_avg_log"),
            (
                (pl.col("amount_paid") - pl.col("_sender_mean").fill_null(global_mean))
                / (
                    pl.when(pl.col("_sender_std").fill_null(1.0) <= 1e-9)
                    .then(1.0)
                    .otherwise(pl.col("_sender_std").fill_null(1.0))
                )
            )
            .cast(pl.Float32)
            .fill_nan(0.0)
            .fill_null(0.0)
            .clip(-10.0, 10.0)  # prevent explosion for unseen senders in val/test
            .alias("sender_zscore"),
            pl.col("_receiver_count").fill_null(0.0).log1p().alias("receiver_activity"),
            pl.col("_bank_pair_count").fill_null(0.0).log1p().alias("bank_pair_freq"),
        ]
    ).drop(
        [
            "_sender_count",
            "_sender_mean",
            "_sender_std",
            "_sender_unique_recipients",
            "_receiver_count",
            "_bank_pair_count",
        ]
    )
    print(f"  [{split_name}] train-only aggregates in {time.time() - t0:.1f}s")
    return df


def add_bucket_window_features(df: "pl.DataFrame", split_name: str) -> "pl.DataFrame":
    import polars as pl

    t0 = time.time()
    df = df.with_columns(
        [
            pl.col("timestamp").dt.truncate("1h").alias("_hour_bucket"),
            pl.col("timestamp").dt.truncate("1d").alias("_day_bucket"),
        ]
    )
    hourly = df.group_by(["from_account", "_hour_bucket"]).agg(
        pl.len().cast(pl.Float32).alias("txn_count_1h")
    )
    daily = df.group_by(["from_account", "_day_bucket"]).agg(
        [
            pl.len().cast(pl.Float32).alias("txn_count_24h"),
            pl.col("to_account").n_unique().cast(pl.Float32).alias("_unique_recipients_24h"),
        ]
    )
    df = df.join(hourly, on=["from_account", "_hour_bucket"], how="left").join(
        daily, on=["from_account", "_day_bucket"], how="left"
    )
    df = df.with_columns(
        [
            pl.col("txn_count_1h").fill_null(0.0),
            pl.col("txn_count_24h").fill_null(0.0),
            pl.when(pl.col("txn_count_24h") > 0)
            .then((pl.col("_unique_recipients_24h") / pl.col("txn_count_24h")).clip(0.0, 1.0))
            .otherwise(0.0)
            .cast(pl.Float32)
            .alias("fan_out_ratio"),
        ]
    ).drop(["_hour_bucket", "_day_bucket", "_unique_recipients_24h"])
    print(f"  [{split_name}] bucket window features in {time.time() - t0:.1f}s")
    return df


def add_circular_flag(df: "pl.DataFrame", split_name: str) -> "pl.DataFrame":
    import polars as pl

    if df.is_empty():
        return df.with_columns(pl.lit(0).cast(pl.Int8).alias("circular_flag"))

    t0 = time.time()
    work = df.with_row_index("_row_id").sort("timestamp")
    base = work.select(["_row_id", "timestamp", "from_account", "to_account"]).sort("timestamp")
    reverse = base.select(
        [
            pl.col("_row_id").alias("_rev_row_id"),
            pl.col("timestamp").alias("_rev_timestamp"),
            pl.col("from_account").alias("_rev_from_account"),
            pl.col("to_account").alias("_rev_to_account"),
        ]
    ).sort("_rev_timestamp")

    matches = base.join_asof(
        reverse,
        left_on="timestamp",
        right_on="_rev_timestamp",
        by_left=["from_account", "to_account"],
        by_right=["_rev_to_account", "_rev_from_account"],
        strategy="forward",
        tolerance="48h",
    )
    flags = matches.select(
        [
            "_row_id",
            (
                pl.col("_rev_row_id").is_not_null()
                & (pl.col("_rev_row_id") != pl.col("_row_id"))
            )
            .cast(pl.Int8)
            .alias("circular_flag"),
        ]
    )
    out = work.join(flags, on="_row_id", how="left").drop("_row_id")
    print(f"  [{split_name}] circular flags in {time.time() - t0:.1f}s")
    return out


def add_amount_percentile(df: "pl.DataFrame", split_name: str) -> "pl.DataFrame":
    import polars as pl

    t0 = time.time()
    df = df.with_columns(
        (
            pl.col("amount_paid").rank("average").over("from_bank")
            / pl.len().over("from_bank").cast(pl.Float64)
        )
        .fill_nan(0.0)
        .fill_null(0.0)
        .cast(pl.Float32)
        .alias("amount_percentile_bank")
    )
    print(f"  [{split_name}] bank amount percentile in {time.time() - t0:.1f}s")
    return df


def add_large_dataset_features(
    train: "pl.DataFrame",
    val: "pl.DataFrame",
    test: "pl.DataFrame",
) -> tuple["pl.DataFrame", "pl.DataFrame", "pl.DataFrame"]:
    print("\n[4/6] Train-only aggregates + large-data features...")
    stats = build_train_stats(train)
    train = apply_train_stats(train, stats, "train")
    val = apply_train_stats(val, stats, "val")
    test = apply_train_stats(test, stats, "test")

    enriched = []
    for name, split in [("train", train), ("val", val), ("test", test)]:
        split = add_bucket_window_features(split, name)
        split = add_circular_flag(split, name)
        split = add_amount_percentile(split, name)
        enriched.append(split)
        log_memory(f"after {name} feature enrich")
        gc.collect()
    return enriched[0], enriched[1], enriched[2]


def select_features(df: "pl.DataFrame") -> "pl.DataFrame":
    import polars as pl

    missing = [col for col in FEATURE_COLS if col not in df.columns]
    if missing:
        raise ValueError(f"Missing engineered feature columns: {missing}")
    return df.select(FEATURE_COLS).with_columns(
        [
            *[
                pl.col(col)
                .cast(pl.Float32, strict=False)
                .fill_nan(0.0)
                .fill_null(0.0)
                .alias(col)
                for col in NUMERIC_FEATURES
            ],
            pl.col("is_laundering").cast(pl.Int8, strict=False).fill_null(0),
        ]
    )


def write_splits(
    out_dir: Path,
    train: "pl.DataFrame",
    val: "pl.DataFrame",
    test: "pl.DataFrame",
) -> None:
    print("\n[6/6] Writing prepared parquet splits...")
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in [("train", train), ("val", val), ("test", test)]:
        path = out_dir / f"{name}.parquet"
        df.write_parquet(path, compression="zstd")
        fraud = int(df["is_laundering"].sum())
        print(f"  {name:5s}: {df.height:>10,} rows | fraud={fraud:,} -> {path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", default=str(DEFAULT_SOURCE), help="HI-Large_Trans.parquet path")
    parser.add_argument("--sample", type=int, default=5_000_000, help="Rows to prepare")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output directory for train/val/test parquet")
    parser.add_argument("--threads", type=int, default=0, help="Set POLARS_MAX_THREADS before import")
    parser.add_argument("--all-fraud-min-sample", type=int, default=1_000_000)
    parser.add_argument("--max-fraud-share", type=float, default=0.20)
    parser.add_argument(
        "--sample-strategy",
        choices=["head", "distributed"],
        default="head",
        help="head is fastest time-window sampling; distributed scans more row groups.",
    )
    args = parser.parse_args()

    if args.threads > 0:
        os.environ.setdefault("POLARS_MAX_THREADS", str(args.threads))

    try:
        import polars as pl  # noqa: F401
    except ImportError:
        print("ERROR: polars not installed. Run: pip install polars pyarrow")
        sys.exit(1)

    source = Path(args.file).expanduser()
    if not source.exists():
        print(f"ERROR: Dataset not found: {source}")
        sys.exit(1)
    if source.suffix.lower() != ".parquet":
        print("ERROR: This v4 pipeline expects Parquet input. Convert CSV to Parquet first.")
        sys.exit(1)

    out_dir = Path(args.out).expanduser()
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir

    total_t0 = time.time()
    df = load_parquet_sample(
        source,
        sample=args.sample,
        all_fraud_min_sample=args.all_fraud_min_sample,
        max_fraud_share=args.max_fraud_share,
        sample_strategy=args.sample_strategy,
    )
    train, val, test = split_stratified_by_time(df)
    del df
    gc.collect()

    train, val, test = add_row_features(train, val, test)
    train, val, test = add_large_dataset_features(train, val, test)

    print("\n[5/6] Selecting final model features...")
    train = select_features(train)
    val = select_features(val)
    test = select_features(test)
    print(f"  Final feature count: {len(NUMERIC_FEATURES)}")
    print(f"  Features: {NUMERIC_FEATURES}")

    write_splits(out_dir, train, val, test)
    print(f"\nTotal prepare time: {time.time() - total_t0:.1f}s")
    print("Next: .venv/bin/python ai-engine/scripts/train_models.py --fast --checkpoint")


if __name__ == "__main__":
    main()
