"""
Download the IBM AML dataset from KaggleHub and place HI-Large_Trans.parquet
under ai-engine/data.

The training pipeline reads Parquet only. If KaggleHub provides the source as
CSV, this script converts it with Polars lazy scanning and ZSTD compression.
No pandas is used.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = "ealtman2019/ibm-transactions-for-anti-money-laundering-aml"
DEFAULT_OUT = ROOT / "data" / "HI-Large_Trans.parquet"


def find_source(download_dir: Path) -> Path:
    parquet_candidates = sorted(download_dir.rglob("HI-Large_Trans.parquet"))
    if parquet_candidates:
        return parquet_candidates[0]

    csv_candidates = sorted(download_dir.rglob("HI-Large_Trans.csv"))
    if csv_candidates:
        return csv_candidates[0]

    generic_large = sorted(download_dir.rglob("*Large*Trans*.parquet")) + sorted(download_dir.rglob("*Large*Trans*.csv"))
    if generic_large:
        return generic_large[0]

    raise FileNotFoundError(f"Could not find HI-Large_Trans CSV/Parquet under {download_dir}")


def copy_or_convert(source: Path, out: Path, compression: str, threads: int) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    if source.suffix.lower() == ".parquet":
        if source.resolve() != out.resolve():
            shutil.copy2(source, out)
        print(f"Parquet ready: {out}")
        return

    if source.suffix.lower() != ".csv":
        raise ValueError(f"Unsupported dataset file: {source}")

    if threads > 0:
        import os

        os.environ.setdefault("POLARS_MAX_THREADS", str(threads))

    try:
        import polars as pl
    except ImportError:
        print("ERROR: polars is required. Install with: python -m pip install polars pyarrow")
        sys.exit(1)

    print(f"Converting CSV -> Parquet with Polars: {source}")
    (
        pl.scan_csv(source, try_parse_dates=True, infer_schema_length=100_000)
        .sink_parquet(out, compression=compression)
    )
    print(f"Parquet ready: {out}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--compression", default="zstd", choices=["zstd", "snappy", "lz4", "uncompressed"])
    args = parser.parse_args()

    try:
      import kagglehub
    except ImportError:
        print("ERROR: kagglehub is required. Install with: python -m pip install kagglehub")
        sys.exit(1)

    download_dir = Path(kagglehub.dataset_download(args.dataset))
    print(f"Path to dataset files: {download_dir}")
    source = find_source(download_dir)
    print(f"Selected source: {source}")
    copy_or_convert(source, Path(args.out), args.compression, args.threads)


if __name__ == "__main__":
    main()
