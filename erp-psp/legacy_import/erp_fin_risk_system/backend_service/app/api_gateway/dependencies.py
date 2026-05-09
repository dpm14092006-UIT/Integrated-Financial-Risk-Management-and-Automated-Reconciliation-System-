from ..core.config import Settings
from ..core.duckdb_manager import DuckDBConnectionPool


settings = Settings()


def _active_settings() -> Settings:
    if settings.use_demo_db:
        return Settings(duckdb_path=settings.demo_duckdb_path)
    return settings


duckdb_pool = DuckDBConnectionPool(_active_settings())


def get_db():
    with duckdb_pool.connect() as conn:
        yield conn
