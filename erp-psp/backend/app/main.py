from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as api_v1_router
from app.core.config import get_settings
from app.core.events import configure_logging
from app.db.connection import connect
from app.db.migrations import run_migrations
from app.db.seed import seed_psp_data


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings)
    db_connection = connect(settings.database_path)
    run_migrations(db_connection)
    if settings.environment.lower() in {"development", "demo", "test"}:
        seed_psp_data(db_connection)
    redis_client = redis.from_url(settings.redis_url, decode_responses=True)
    await redis_client.ping()

    app.state.settings = settings
    app.state.db = db_connection
    app.state.redis = redis_client

    try:
        yield
    finally:
        await redis_client.aclose()
        db_connection.close()


settings = get_settings()
app = FastAPI(
    title="ERP PSP Backend",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_v1_router, prefix="/api/v1")


@app.get("/health", tags=["system"])
async def health(request: Request) -> dict[str, str]:
    request.app.state.db.execute("SELECT 1").fetchone()
    await request.app.state.redis.ping()
    return {"status": "ok", "db": "connected", "redis": "connected"}
