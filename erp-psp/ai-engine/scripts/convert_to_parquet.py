"""
Convert IBM AML CSV files to compressed Parquet with Polars.

This is the only CSV touchpoint in the v4 pipeline. Downstream prepare and
training steps must read Parquet only.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "data"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True, help="Source IBM AML CSV file, e.g. HI-Large_Trans.csv")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output directory or full .parquet path")
    parser.add_argument("--threads", type=int, default=0, help="Set POLARS_MAX_THREADS before import")
    parser.add_argument("--compression", default="zstd", choices=["zstd", "snappy", "lz4", "uncompressed"])
    parser.add_argument("--separator", default=",")
    args = parser.parse_args()

    if args.threads > 0:
        os.environ.setdefault("POLARS_MAX_THREADS", str(args.threads))

    try:
        import polars as pl
    except ImportError:
        print("ERROR: polars not installed. Run: pip install polars pyarrow")
        sys.exit(1)

    source = Path(args.file).expanduser()
    if not source.exists():
        print(f"ERROR: CSV source not found: {source}")
        sys.exit(1)
    if source.suffix.lower() != ".csv":
        print("ERROR: convert_to_parquet expects a .csv source.")
        sys.exit(1)

    out = Path(args.out).expanduser()
    if out.suffix.lower() != ".parquet":
        out.mkdir(parents=True, exist_ok=True)
        out = out / f"{source.stem}.parquet"
    else:
        out.parent.mkdir(parents=True, exist_ok=True)

    print(f"Scanning CSV with Polars: {source}")
    print(f"Writing Parquet: {out}")
    t0 = time.time()
    (
        pl.scan_csv(
            source,
            separator=args.separator,
            try_parse_dates=True,
            infer_schema_length=100_000,
            ignore_errors=False,
        )
        .sink_parquet(out, compression=args.compression)
    )
    size_gb = out.stat().st_size / 1e9
    print(f"Done in {time.time() - t0:.1f}s | output={size_gb:.2f}GB")


if __name__ == "__main__":
    main()
