from __future__ import annotations

import asyncio
import logging
from time import monotonic

try:
    import aioredis
except TypeError:
    import redis.asyncio as aioredis

from app.core.events import BaseEvent, EventType

logger = logging.getLogger(__name__)


class EventPublisher:
    CHANNEL_MAP = {
        EventType.RISK_ALERT: "risk.alerts",
        EventType.RECON_COMPLETED: "recon.updates",
        EventType.JOURNAL_POSTED: "ledger.posts",
        EventType.TRANSACTION_IMPORT: "transaction.imports",
    }

    _COOLDOWN_SECONDS = 30.0
    _PUBLISH_TIMEOUT_SECONDS = 0.25

    def __init__(self, redis_url: str):
        self.redis = aioredis.from_url(
            redis_url,
            max_connections=20,
            socket_connect_timeout=0.2,
            socket_timeout=0.2,
            retry_on_timeout=False,
        )
        self._skip_until = 0.0

    async def publish(self, event: BaseEvent) -> None:
        now = monotonic()
        if now < self._skip_until:
            return

        channel = self.CHANNEL_MAP[event.event_type]
        payload = event.model_dump_json()
        assert len(payload.encode("utf-8")) < 4096, "event payload must be smaller than 4096 bytes"
        try:
            await asyncio.wait_for(
                self.redis.publish(channel, payload),
                timeout=self._PUBLISH_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            self._skip_until = monotonic() + self._COOLDOWN_SECONDS
            logger.warning("Skipping event publish to %s because Redis is unavailable: %s", channel, exc)

    async def close(self) -> None:
        try:
            await self.redis.aclose()
        except Exception:
            logger.debug("Redis publisher close failed", exc_info=True)
