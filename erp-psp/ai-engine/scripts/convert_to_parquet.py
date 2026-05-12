"""
convert_to_parquet.py
─────────────────────
One-time conversion: IBM AML CSV → Parquet (ZSTD compression).
DuckDB streams the CSV without loading into RAM — safe for 17GB+ files.

Usage:
  cd erp-psp/ai-engine
  python scripts/convert_to_parquet.py --file /path/to/HI-Large_Trans.csv
  python scripts/convert_to_parquet.py --file /path/to/HI-Large_Trans.csv --threads 8 --memory-gb 16
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data"

DEFAULT_CSV = Path("/Volumes/Data/FINANCE SYSTEM/erp-psp/data/HI-Large_Trans.csv")


def convert(csv_path: Path, out_path: Path, threads: int, memory_gb: int) -> None:
    try:
        import duckdb
    except ImportError:
        print("ERROR: duckdb not installed. Run: pip install duckdb")
        sys.exit(1)

    print(f"Source : {csv_path}  ({csv_path.stat().st_size / 1e9:.2f} GB)")
    print(f"Target : {out_path}")
    print(f"Threads: {threads}  |  Memory limit: {memory_gb} GB")

    con = duckdb.connect()
    con.execute(f"SET threads = {threads}")
    con.execute(f"SET memory_limit = '{memory_gb}GB'")

    # Peek schema first
    print("\nDetecting schema...")
    schema = con.execute(
        f"DESCRIBE SELECT * FROM read_csv_auto('{csv_path}', header=true, parallel=true) LIMIT 0"
    ).fetchall()
    print(f"  Columns ({len(schema)}):")
    for col_name, col_type, *_ in schema:
        print(f"    {col_name}: {col_type}")

    out_path.parent.mkdir(parents=True, exist_ok=True)

    print("\nConverting CSV → Parquet (ZSTD)... This may take 10–30 minutes for 17GB files.")
    t0 = time.time()

    con.execute(f"""
        COPY (
            SELECT *
            FROM read_csv_auto(
                '{csv_path}',
                header = true,
                parallel = true,
                ignore_errors = true
            )
        )
        TO '{out_path}'
        (
            FORMAT PARQUET,
            COMPRESSION ZSTD,
            ROW_GROUP_SIZE 1000000
        )
    """)

    elapsed = time.time() - t0
    out_size_gb = out_path.stat().st_size / 1e9
    in_size_gb  = csv_path.stat().st_size / 1e9
    ratio = out_size_gb / in_size_gb

    print(f"\nDone in {elapsed:.0f}s  ({elapsed/60:.1f} min)")
    print(f"  CSV  size : {in_size_gb:.2f} GB")
    print(f"  Parquet   : {out_size_gb:.2f} GB  ({ratio:.1%} of original)")

    # Verify
    print("\nVerifying output...")
    stats = con.execute(f"""
        SELECT
            COUNT(*)          AS total_rows,
            SUM("Is Laundering") AS fraud_rows,
            MIN("Timestamp")  AS earliest,
            MAX("Timestamp")  AS latest
        FROM read_parquet('{out_path}')
    """).fetchone()

    total, fraud, earliest, latest = stats
    print(f"  Total rows : {total:,}")
    print(f"  Fraud rows : {fraud:,}  ({fraud / total:.3%})")
    print(f"  Date range : {earliest}  →  {latest}")

    con.close()
    print(f"\nParquet saved to: {out_path}")
    print("Next step: python scripts/prepare_ibm_dataset.py --file", out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert IBM AML CSV to Parquet")
    parser.add_argument("--file",      default=str(DEFAULT_CSV),  help="Path to input CSV")
    parser.add_argument("--out",       default=None,               help="Output .parquet path (default: same dir as CSV)")
    parser.add_argument("--threads",   type=int, default=16,       help="DuckDB thread count")
    parser.add_argument("--memory-gb", type=int, default=32,       help="DuckDB memory limit in GB")
    args = parser.parse_args()

    csv_path = Path(args.file)
    if not csv_path.exists():
        print(f"ERROR: File not found: {csv_path}")
        sys.exit(1)

    if args.out:
        out_path = Path(args.out)
    else:
        # Same directory, replace extension
        out_path = csv_path.with_suffix(".parquet")

    convert(csv_path, out_path, args.threads, args.memory_gb)


if __name__ == "__main__":
    main()
