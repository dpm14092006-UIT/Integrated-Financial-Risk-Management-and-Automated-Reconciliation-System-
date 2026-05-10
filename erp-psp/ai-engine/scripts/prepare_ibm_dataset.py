"""
prepare_ibm_dataset.py (v3 - No Data Leakage)
──────────────────────────────────────────────
Load IBM AML HI-Small_Trans.csv, engineer features WITHOUT data leakage,
stratified-sample 1 million rows, and export train/val/test splits as Parquet.

CRITICAL ANTI-LEAKAGE DESIGN:
  1. Row-level features (no group-by) are computed on full sample — safe
  2. Aggregate features (sender stats) are computed ONLY on train split,
     then applied to val/test via join (fill_null=0 for unseen senders)
  3. sender_fraud_rate is EXCLUDED (target encoding = direct label leakage)

11 Final Features:
  Row-level (8): amount_log_norm, is_round_number, high_risk_channel,
                 currency_risk, is_cross_border, has_fx_conversion,
                 fx_diff_ratio, is_high_value
  Train-only aggregates (3): sender_activity, sender_zscore, sender_avg_log

Dataset: IBM Transactions for Anti-Money Laundering (AML)
File:    HI-Small_Trans.csv  (453 MB, ~5.08M rows)

Usage:
  cd erp-psp/ai-engine
  python scripts/prepare_ibm_dataset.py
  python scripts/prepare_ibm_dataset.py --sample 500000
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

DEFAULT_SOURCE = Path(r"D:\Finance System\erp_fin_risk_system\data\HI-Small_Trans.csv")

CRYPTO_FORMATS = {"Bitcoin", "Crypto"}
HIGH_RISK_CURRENCIES = {"Bitcoin", "Ethereum", "USDT", "XMR"}


# ──────────────────────────────────────────────────────────────────────────────
# Step 1: Load CSV
# ──────────────────────────────────────────────────────────────────────────────
def load_csv(path: Path) -> "pl.DataFrame":
    import polars as pl

    print(f"Loading {path} ...")
    t0 = time.time()

    df = pl.read_csv(path, infer_schema_length=10_000, ignore_errors=True)

    rename = {}
    if "Account" in df.columns:
        rename["Account"] = "from_account"
    if "Account_duplicated_0" in df.columns:
        rename["Account_duplicated_0"] = "to_account"
    if "Account.1" in df.columns:
        rename["Account.1"] = "to_account"

    rename.update({
        "From Bank":          "from_bank",
        "To Bank":            "to_bank",
        "Amount Received":    "amount_received",
        "Receiving Currency": "receiving_currency",
        "Amount Paid":        "amount_paid",
        "Payment Currency":   "payment_currency",
        "Payment Format":     "payment_format",
        "Is Laundering":      "is_laundering",
    })
    rename = {k: v for k, v in rename.items() if k in df.columns}
    df = df.rename(rename)

    elapsed = time.time() - t0
    fraud_n = int(df["is_laundering"].sum())
    total = len(df)
    print(f"  Loaded {total:,} rows in {elapsed:.1f}s")
    print(f"  Fraud: {fraud_n:,} ({fraud_n / total:.3%})  |  Legit: {total - fraud_n:,}")
    return df


# ──────────────────────────────────────────────────────────────────────────────
# Step 2: Stratified sample
# ──────────────────────────────────────────────────────────────────────────────
def stratified_sample(df: "pl.DataFrame", n: int, seed: int = 42) -> "pl.DataFrame":
    import polars as pl

    total = len(df)
    if n >= total:
        print(f"  Sample {n:,} >= total {total:,} -- using full dataset")
        return df.sample(fraction=1.0, seed=seed)

    fraud_total = int(df["is_laundering"].sum())
    legit_total = total - fraud_total
    fraud_rate  = fraud_total / total

    n_fraud = min(fraud_total, max(1, int(n * fraud_rate)))
    n_legit = n - n_fraud

    print(f"\nStratified sampling -> {n:,} rows")
    print(f"  Fraud: {n_fraud:,} / {fraud_total:,}  |  Legit: {n_legit:,} / {legit_total:,}")

    fraud_df = df.filter(pl.col("is_laundering") == 1).sample(n=n_fraud, seed=seed)
    legit_df = df.filter(pl.col("is_laundering") == 0).sample(n=n_legit, seed=seed)

    sampled = pl.concat([fraud_df, legit_df]).sample(fraction=1.0, seed=seed)
    print(f"  Actual fraud rate: {sampled['is_laundering'].mean():.3%}")
    return sampled


# ──────────────────────────────────────────────────────────────────────────────
# Step 3a: Row-level features — SAFE to compute on full sample (no group-by)
# ──────────────────────────────────────────────────────────────────────────────
def engineer_row_features(df: "pl.DataFrame") -> "pl.DataFrame":
    """
    8 row-level features: each computed per-transaction with no reference
    to other rows. Zero leakage risk.
    """
    import polars as pl

    print("\n[Feature Engineering] Step A: 8 row-level features (no leakage)...")
    t0 = time.time()

    df = df.with_columns([
        pl.col("amount_paid").cast(pl.Float64).fill_null(0.0),
        pl.col("amount_received").cast(pl.Float64).fill_null(0.0),
        pl.col("from_bank").cast(pl.Int64).fill_null(0),
        pl.col("to_bank").cast(pl.Int64).fill_null(0),
    ])

    # 1. amount_log_norm
    df = df.with_columns([
        pl.col("amount_paid").map_elements(
            lambda x: math.log(x + 1) if x and x > 0 else 0.0,
            return_dtype=pl.Float64,
        ).alias("amount_log"),
    ])
    max_log = df["amount_log"].max() or 1.0
    df = df.with_columns([
        (pl.col("amount_log") / max_log).alias("amount_log_norm"),
    ])

    # 2. is_round_number
    df = df.with_columns([
        pl.col("amount_paid").map_elements(
            lambda x: 1 if x and x > 0 and (x % 1000 == 0 or x % 10000 == 0) else 0,
            return_dtype=pl.Int8,
        ).alias("is_round_number"),
    ])

    # 3. high_risk_channel
    df = df.with_columns([
        pl.col("payment_format").map_elements(
            lambda f: 1 if f in CRYPTO_FORMATS else 0,
            return_dtype=pl.Int8,
        ).alias("high_risk_channel"),
    ])

    # 4. currency_risk
    df = df.with_columns([
        pl.col("payment_currency").map_elements(
            lambda c: 1 if c in HIGH_RISK_CURRENCIES else 0,
            return_dtype=pl.Int8,
        ).alias("currency_risk"),
    ])

    # 5. is_cross_border
    df = df.with_columns([
        (pl.col("from_bank") != pl.col("to_bank")).cast(pl.Int8).alias("is_cross_border"),
    ])

    # 6. has_fx_conversion
    df = df.with_columns([
        (
            (pl.col("amount_received") - pl.col("amount_paid")).abs()
            > (pl.col("amount_paid") * 0.001)
        ).cast(pl.Int8).alias("has_fx_conversion"),
    ])

    # 7. fx_diff_ratio
    df = df.with_columns([
        (
            (pl.col("amount_received") - pl.col("amount_paid")).abs()
            / (pl.col("amount_paid") + 1e-9)
        ).cast(pl.Float32).fill_nan(0.0).alias("fx_diff_ratio"),
    ])

    # 8. is_high_value — computed on full sample (no label used) — safe
    amount_95 = df["amount_paid"].quantile(0.95) or 10000.0
    df = df.with_columns([
        (pl.col("amount_paid") > amount_95).cast(pl.Int8).alias("is_high_value"),
    ])

    # Cast label
    df = df.with_columns([pl.col("is_laundering").cast(pl.Int8)])

    print(f"  Done in {time.time()-t0:.1f}s")
    return df


# ──────────────────────────────────────────────────────────────────────────────
# Step 3b: Aggregate sender features — computed on TRAIN ONLY, applied to all
# ──────────────────────────────────────────────────────────────────────────────
def add_sender_features(
    df_source: "pl.DataFrame",   # train split — stats are computed here
    df_target: "pl.DataFrame",   # split to enrich (train/val/test)
    split_name: str = "?",
) -> "pl.DataFrame":
    """
    Compute sender-level aggregates on df_source (train), then join to df_target.
    Unseen senders in val/test get fill_null=0 (conservative, leak-free).

    3 aggregate features:
      - sender_activity:     log(# transactions by this sender in train)
      - sender_avg_amount:   log(mean amount of this sender in train)
      - sender_zscore:       (this_amount - sender_mean) / sender_std  [train stats]
    """
    import polars as pl

    t0 = time.time()

    # Compute stats on source (train) only
    sender_stats = df_source.group_by("from_account").agg([
        pl.col("amount_paid").count().cast(pl.Float32).alias("_s_count"),
        pl.col("amount_paid").mean().alias("_s_mean"),
        pl.col("amount_paid").std().fill_null(0.0).alias("_s_std"),
    ])

    df_target = df_target.join(sender_stats, on="from_account", how="left")

    df_target = df_target.with_columns([
        # sender_activity = log(1 + #transactions)
        pl.col("_s_count").fill_null(1.0).log1p().alias("sender_activity"),

        # sender_avg_amount = log(1 + mean_amount)
        pl.col("_s_mean").fill_null(df_source["amount_paid"].mean() or 0.0)
          .map_elements(lambda x: math.log(x + 1) if x and x > 0 else 0.0,
                        return_dtype=pl.Float64).alias("sender_avg_log"),

        # sender_zscore = (amount - mean) / std  — fill unseen with 0
        (
            (pl.col("amount_paid") - pl.col("_s_mean").fill_null(df_source["amount_paid"].mean() or 0.0))
            / (pl.col("_s_std").fill_null(1.0) + 1e-9)
        ).cast(pl.Float32).fill_nan(0.0).fill_null(0.0).alias("sender_zscore"),
    ])

    df_target = df_target.drop(["_s_count", "_s_mean", "_s_std"])

    n_unseen = df_target.filter(pl.col("sender_activity") == math.log(2.0)).height
    print(f"  [{split_name}] sender features added in {time.time()-t0:.1f}s")
    return df_target


# ──────────────────────────────────────────────────────────────────────────────
# Step 4: Stratified train / val / test split 70 / 15 / 15
# ──────────────────────────────────────────────────────────────────────────────
def split_dataset(
    df: "pl.DataFrame",
    train_frac: float = 0.70,
    val_frac:   float = 0.15,
    seed: int = 42,
) -> tuple["pl.DataFrame", "pl.DataFrame", "pl.DataFrame"]:
    import polars as pl

    print("\nSplitting 70 / 15 / 15 (stratified by label)...")

    fraud = df.filter(pl.col("is_laundering") == 1).sample(fraction=1.0, seed=seed)
    legit = df.filter(pl.col("is_laundering") == 0).sample(fraction=1.0, seed=seed)

    def _split(sub: "pl.DataFrame"):
        n       = len(sub)
        n_train = int(n * train_frac)
        n_val   = int(n * val_frac)
        return sub[:n_train], sub[n_train:n_train + n_val], sub[n_train + n_val:]

    tr_f, va_f, te_f = _split(fraud)
    tr_l, va_l, te_l = _split(legit)

    train = pl.concat([tr_f, tr_l]).sample(fraction=1.0, seed=seed)
    val   = pl.concat([va_f, va_l]).sample(fraction=1.0, seed=seed)
    test  = pl.concat([te_f, te_l]).sample(fraction=1.0, seed=seed)

    for name, split in [("Train", train), ("Val", val), ("Test", test)]:
        fr = int(split["is_laundering"].sum())
        print(f"  {name:5s}: {len(split):>8,} rows  |  Fraud: {fr:,} ({fr / len(split):.3%})")

    return train, val, test


# ──────────────────────────────────────────────────────────────────────────────
# Select final feature columns
# ──────────────────────────────────────────────────────────────────────────────
FEATURE_COLS = [
    "amount_log_norm", "is_round_number", "high_risk_channel",
    "currency_risk", "is_cross_border", "has_fx_conversion", "fx_diff_ratio",
    "is_high_value",
    "sender_activity", "sender_avg_log", "sender_zscore",
    "is_laundering",
]


def select_features(df: "pl.DataFrame") -> "pl.DataFrame":
    available = [c for c in FEATURE_COLS if c in df.columns]
    return df.select(available)


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", default=str(DEFAULT_SOURCE))
    parser.add_argument("--sample", type=int, default=1_000_000)
    parser.add_argument("--out", default="data")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    try:
        import polars as pl  # noqa: F401
    except ImportError:
        print("ERROR: polars not installed. Run: pip install polars")
        sys.exit(1)

    source = Path(args.file)
    if not source.exists():
        print(f"ERROR: Dataset not found: {source}")
        sys.exit(1)

    out_dir = ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    t_total = time.time()

    # Step 1-2: Load + Sample
    df = load_csv(source)
    df = stratified_sample(df, n=args.sample, seed=args.seed)

    # Step 3a: Row-level features (no leakage)
    df = engineer_row_features(df)

    # Step 4: SPLIT FIRST before any aggregate features
    print("\n[Feature Engineering] Step B: Split FIRST, then compute aggregates")
    train_raw, val_raw, test_raw = split_dataset(df, seed=args.seed)

    # Step 3b: Sender aggregate features — train stats only, applied to each split
    print("\n[Feature Engineering] Step C: Sender aggregates (train-only stats)...")
    train = add_sender_features(train_raw, train_raw, "train")
    val   = add_sender_features(train_raw, val_raw,   "val")
    test  = add_sender_features(train_raw, test_raw,  "test")

    # Select final feature columns
    train = select_features(train)
    val   = select_features(val)
    test  = select_features(test)

    n_feats = len([c for c in train.columns if c != "is_laundering"])
    print(f"\n  Final feature count: {n_feats}")
    print(f"  Columns: {[c for c in train.columns if c != 'is_laundering']}")

    # Step 5: Write parquet
    print("\nWriting parquet files...")
    train.write_parquet(out_dir / "train.parquet")
    val.write_parquet(out_dir / "val.parquet")
    test.write_parquet(out_dir / "test.parquet")

    print(f"  train.parquet  {len(train):>8,} rows  ->  {out_dir / 'train.parquet'}")
    print(f"  val.parquet    {len(val):>8,} rows  ->  {out_dir / 'val.parquet'}")
    print(f"  test.parquet   {len(test):>8,} rows  ->  {out_dir / 'test.parquet'}")
    print(f"\nTotal time: {time.time() - t_total:.1f}s")
    print("Next step: python scripts/train_models.py")


if __name__ == "__main__":
    main()
