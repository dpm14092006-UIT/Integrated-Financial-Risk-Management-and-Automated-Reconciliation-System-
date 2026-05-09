from pathlib import Path

import duckdb


def connect(database_path: str) -> duckdb.DuckDBPyConnection:
    db_path = Path(database_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(db_path))
