import re
from pathlib import Path

import duckdb
import polars as pl

_SAFE_TABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class DuckDBTableLoader:
    def load_table(self, df: pl.DataFrame, table_name: str, db_path: str) -> None:
        if not _SAFE_TABLE_NAME.match(table_name):
            raise ValueError(f"Invalid table name: {table_name!r}")
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = duckdb.connect(db_path)
        try:
            conn.register("df_tmp", df.to_arrow())
            conn.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM df_tmp")
        finally:
            conn.close()
