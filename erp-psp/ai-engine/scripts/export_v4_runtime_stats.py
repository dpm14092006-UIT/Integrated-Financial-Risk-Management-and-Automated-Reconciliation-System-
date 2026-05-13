from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import polars as pl


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--train-parquet", required=True)
    parser.add_argument("--out-json", required=True)
    args = parser.parse_args()

    train_path = Path(args.train_parquet)
    out_path = Path(args.out_json)

    row = (
        pl.scan_parquet(train_path)
        .select(
            pl.len().alias("rows"),
            pl.col("is_laundering").mean().alias("fraud_rate"),
            pl.col("amount_log_norm").max().alias("amount_log_norm_max"),
            pl.col("amount_percentile_bank").quantile(0.95).alias("amount_percentile_bank_p95"),
        )
        .collect()
        .to_dicts()[0]
    )

    payload = {
        "rows": int(row["rows"]),
        "fraud_rate": float(row["fraud_rate"] or 0.0),
        "amount_log_norm_max": float(row["amount_log_norm_max"] or 1.0),
        "amount_percentile_bank_p95": float(row["amount_percentile_bank_p95"] or 0.95),
        "derived_amount_log_max": 25.0,
        "generated_from": str(train_path),
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"saved -> {out_path}")


if __name__ == "__main__":
    main()
