from collections.abc import Iterator
from typing import Annotated

import duckdb
import redis.asyncio as redis
from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.event_publisher import EventPublisher


SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_db(request: Request) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open a fresh per-request DuckDB connection and close it when done.

    Sharing a single connection across concurrent async handlers is not
    thread-safe.  DuckDB supports multiple simultaneous read/write connections
    to the same file, so opening one per request eliminates the race condition.
    """
    settings: Settings = request.app.state.settings
    conn = duckdb.connect(settings.database_path)
    try:
        yield conn
    finally:
        conn.close()


def get_redis(request: Request) -> redis.Redis | None:
    return request.app.state.redis


async def get_event_publisher(settings: SettingsDep):
    publisher = EventPublisher(settings.redis_url)
    try:
        yield publisher
    finally:
        await publisher.close()
