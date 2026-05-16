import json
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_path: str = Field(default="./data/erp.duckdb", alias="DATABASE_PATH")
    redis_url: str = Field(default="redis://redis:6379/0", alias="REDIS_URL")
    bentoml_url: str = Field(default="http://ai-engine:3000", alias="BENTOML_URL")
    jwt_secret: str = Field(alias="JWT_SECRET")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_expire_minutes: int = Field(default=30, alias="JWT_EXPIRE_MINUTES")
    environment: str = Field(default="development", alias="ENVIRONMENT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    seed_master_data: bool = Field(default=True, alias="SEED_MASTER_DATA")
    seed_analytics_data: bool = Field(default=False, alias="SEED_ANALYTICS_DATA")
    seed_demo_documents: bool = Field(default=False, alias="SEED_DEMO_DOCUMENTS")
    reconciliation_tolerance: str = Field(default="0.005", alias="RECONCILIATION_TOLERANCE")
    cors_origins_raw: str = Field(
        default="http://localhost:3001,http://frontend:3001",
        alias="CORS_ORIGINS",
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        populate_by_name=True,
        extra="ignore",
    )

    @property
    def cors_origins(self) -> list[str]:
        text = self.cors_origins_raw.strip()
        if not text:
            return []
        if text.startswith("["):
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(origin).strip() for origin in parsed if str(origin).strip()]
        return [origin.strip() for origin in text.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
