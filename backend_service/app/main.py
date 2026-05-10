from contextlib import asynccontextmanager

from fastapi import FastAPI

from .core.config import Settings
from .api_gateway.routers.transactions_router import router as transactions_router
from .api_gateway.routers.accounting_router import router as accounting_router
from .api_gateway.routers.reconciliation_router import router as reconciliation_router
from .api_gateway.routers.realtime_stream import router as realtime_stream_router
from .api_gateway.routers.risk_router import router as risk_router
from .api_gateway.dependencies import duckdb_pool
from .api_gateway.services.schema_manager import SchemaManager

settings = Settings()
_schema_manager = SchemaManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Apply all DDL once at startup so every request finds a ready schema.
    with duckdb_pool.connect() as conn:
        _schema_manager.ensure_schema(conn)
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)


@app.get("/health")
def health_check():
    return {"status": "ok"}


app.include_router(transactions_router, prefix=settings.api_prefix)
app.include_router(accounting_router, prefix=settings.api_prefix)
app.include_router(reconciliation_router, prefix=settings.api_prefix)
app.include_router(realtime_stream_router, prefix=settings.api_prefix)
app.include_router(risk_router, prefix=settings.api_prefix)
