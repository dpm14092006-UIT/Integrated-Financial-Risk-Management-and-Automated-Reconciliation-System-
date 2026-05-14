from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

import redis.asyncio as redis
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as api_v1_router
from app.core.config import get_settings
from app.core.events import configure_logging
from app.db.connection import connect
from app.db.migrations import run_migrations
from app.db.seed import seed_psp_data

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings)

    # Run migrations and seed with a short-lived connection, then close it
    # so per-request connections can open the file without conflict on Windows.
    init_conn = connect(settings.database_path)
    run_migrations(init_conn)
    if settings.environment.lower() in {"development", "demo", "test"}:
        seed_psp_data(init_conn)
    init_conn.close()

    redis_client = redis.from_url(settings.redis_url, decode_responses=True)
    try:
        await redis_client.ping()
        logger.info("Redis connected at %s", settings.redis_url)
    except Exception as exc:
        logger.warning("Redis unavailable (%s) — rate-limiting disabled", exc)
        redis_client = None  # type: ignore[assignment]

    app.state.settings = settings
    app.state.redis = redis_client

    try:
        yield
    finally:
        if redis_client is not None:
            await redis_client.aclose()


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


@app.get("/", tags=["system"])
async def root() -> dict[str, str]:
    return {
        "service": "ERP PSP Backend",
        "status": "ok",
        "health": "/health",
        "docs": "/docs",
        "api": "/api/v1",
    }


@app.get("/health", tags=["system"])
async def health(request: Request) -> dict[str, str]:
    redis_status = "unavailable"
    if request.app.state.redis is not None:
        try:
            await request.app.state.redis.ping()
            redis_status = "connected"
        except Exception:
            redis_status = "error"
    return {"status": "ok", "db": "connected", "redis": redis_status}
