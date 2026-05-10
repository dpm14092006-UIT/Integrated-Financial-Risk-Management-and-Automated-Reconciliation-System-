from dataclasses import dataclass
from pathlib import Path
import os


BASE_DIR = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("ERP_APP_NAME", "ERP Fin Risk System")
    environment: str = os.getenv("ERP_ENV", "dev")
    api_prefix: str = os.getenv("ERP_API_PREFIX", "/api")
    duckdb_path: str = os.getenv(
        "ERP_DUCKDB_PATH", str(BASE_DIR / "data" / "app.duckdb")
    )
    demo_duckdb_path: str = os.getenv(
        "ERP_DEMO_DUCKDB_PATH", str(BASE_DIR / "data" / "app_demo.duckdb")
    )
    use_demo_db: bool = os.getenv("ERP_USE_DEMO_DB", "0") == "1"
    bentoml_url: str = os.getenv("BENTOML_URL", "http://ai-engine:3000")
    redis_url: str = os.getenv("REDIS_URL", "redis://redis:6379/0")
    jwt_secret: str = os.getenv("JWT_SECRET", "change-this-in-production")
    jwt_algorithm: str = os.getenv("JWT_ALGORITHM", "HS256")
    jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))
    reconciliation_tolerance: str = os.getenv("RECONCILIATION_TOLERANCE", "0.005")
