from contextlib import contextmanager
from pathlib import Path
import duckdb

from .config import Settings


class DuckDBConnectionPool:
    def __init__(self, settings: Settings) -> None:
        self._db_path = Path(settings.duckdb_path)
        self._ensure_dir()

    def _ensure_dir(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self):
        conn = duckdb.connect(str(self._db_path))
        try:
            yield conn
        finally:
            conn.close()


@contextmanager
def transaction(conn):
    """Wrap a block of DuckDB statements in BEGIN / COMMIT, rolling back on error."""
    conn.execute("BEGIN")
    try:
        yield
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
