import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import polars as pl

from ..extractors.batch_reader import PolarsBatchReader
from ..transformers.data_cleanser import AccountsCleanser
from ..transformers.feature_engineer import AccountsFeatureBuilder
from ..exporters.parquet_writer import ParquetDataLakeWriter
from ..exporters.duckdb_loader import DuckDBTableLoader


@dataclass
class AccountsPipelineConfig:
    source_csv: str
    output_parquet: str
    duckdb_path: Optional[str] = None
    table_name: str = "dim_accounts"


class AccountsPipeline:
    def __init__(
        self,
        reader: PolarsBatchReader,
        cleanser: AccountsCleanser,
        feature_builder: AccountsFeatureBuilder,
        parquet_writer: ParquetDataLakeWriter,
        duckdb_loader: Optional[DuckDBTableLoader] = None,
    ) -> None:
        self._reader = reader
        self._cleanser = cleanser
        self._feature_builder = feature_builder
        self._parquet_writer = parquet_writer
        self._duckdb_loader = duckdb_loader

    def run(self, config: AccountsPipelineConfig) -> pl.DataFrame:
        df = self._reader.read_csv(config.source_csv)
        cleaned = self._cleanser.clean(df)
        enriched = self._feature_builder.build(cleaned)
        self._parquet_writer.write(enriched, config.output_parquet)

        if self._duckdb_loader and config.duckdb_path:
            self._duckdb_loader.load_table(
                enriched, config.table_name, config.duckdb_path
            )

        return enriched


def _default_paths() -> AccountsPipelineConfig:
    base_dir = Path(__file__).resolve().parents[4]
    return AccountsPipelineConfig(
        source_csv=str(base_dir / "data" / "HI-Large_accounts.csv"),
        output_parquet=str(base_dir / "data" / "processed" / "accounts_cleaned.parquet"),
        duckdb_path=str(base_dir / "data" / "app.duckdb"),
    )


def main() -> None:
    defaults = _default_paths()
    parser = argparse.ArgumentParser(description="Run the accounts data pipeline")
    parser.add_argument("--source", default=defaults.source_csv)
    parser.add_argument("--output", default=defaults.output_parquet)
    parser.add_argument("--duckdb", default=defaults.duckdb_path)
    parser.add_argument("--table", default=defaults.table_name)
    args = parser.parse_args()

    pipeline = AccountsPipeline(
        reader=PolarsBatchReader(),
        cleanser=AccountsCleanser(),
        feature_builder=AccountsFeatureBuilder(),
        parquet_writer=ParquetDataLakeWriter(),
        duckdb_loader=DuckDBTableLoader(),
    )

    config = AccountsPipelineConfig(
        source_csv=args.source,
        output_parquet=args.output,
        duckdb_path=args.duckdb,
        table_name=args.table,
    )

    result = pipeline.run(config)
    summary = {
        "rows": result.height,
        "columns": result.columns,
    }
    print(summary)


if __name__ == "__main__":
    main()
