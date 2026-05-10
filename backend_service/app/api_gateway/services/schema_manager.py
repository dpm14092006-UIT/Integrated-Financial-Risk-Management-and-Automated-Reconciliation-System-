from pathlib import Path

from ...db_architecture.schema_manager import SchemaManager as _DbArchSchemaManager

_DDL_DIR = Path(__file__).resolve().parents[2] / "db_architecture" / "ddl"


class SchemaManager:
    """Thin facade so api_gateway and data_pipeline always apply the same DDL."""

    def __init__(self) -> None:
        self._impl = _DbArchSchemaManager(ddl_dir=_DDL_DIR)

    def ensure_schema(self, conn) -> None:
        self._impl.apply_schema(conn)
