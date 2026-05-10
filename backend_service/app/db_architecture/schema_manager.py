from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

import duckdb


@dataclass(frozen=True)
class SchemaScript:
    name: str
    sql: str


class SchemaManager:
    def __init__(
        self, ddl_dir: Optional[Path] = None, query_dir: Optional[Path] = None
    ) -> None:
        base_dir = Path(__file__).resolve().parent
        self._ddl_dir = ddl_dir or base_dir / "ddl"
        self._query_dir = query_dir or base_dir / "vectorized_queries"

    def list_ddl_scripts(self) -> List[SchemaScript]:
        if not self._ddl_dir.exists():
            return []
        scripts = []
        for path in sorted(self._ddl_dir.glob("*.sql"), key=self._ddl_sort_key):
            scripts.append(SchemaScript(path.name, path.read_text(encoding="utf-8")))
        return scripts

    def apply_schema(self, conn: duckdb.DuckDBPyConnection) -> None:
        for script in self.list_ddl_scripts():
            self._execute_sql(conn, script.sql)

    def apply_schema_to_path(self, db_path: str) -> None:
        conn = duckdb.connect(db_path)
        try:
            self.apply_schema(conn)
        finally:
            conn.close()

    def load_query(self, name: str) -> str:
        path = self._query_dir / name
        if path.suffix != ".sql":
            path = path.with_suffix(".sql")
        if not path.exists():
            raise FileNotFoundError(f"Query not found: {path}")
        return path.read_text(encoding="utf-8")

    def run_query(self, conn: duckdb.DuckDBPyConnection, name: str):
        sql = self.load_query(name)
        return conn.execute(sql)

    def _execute_sql(self, conn: duckdb.DuckDBPyConnection, sql: str) -> None:
        for statement in self._split_sql(sql):
            if not statement:
                continue
            try:
                conn.execute(statement)
            except duckdb.CatalogException as exc:
                if self._is_duplicate_error(str(exc)):
                    continue
                raise

    def _split_sql(self, sql: str) -> Iterable[str]:
        return [chunk.strip() for chunk in sql.split(";") if chunk.strip()]

    def _is_duplicate_error(self, message: str) -> bool:
        normalized = message.lower()
        return "already exists" in normalized

    def _ddl_sort_key(self, path: Path) -> tuple:
        name = path.name.lower()
        if name == "create_table.sql":
            return (0, name)
        if "view" in name:
            return (2, name)
        return (1, name)
