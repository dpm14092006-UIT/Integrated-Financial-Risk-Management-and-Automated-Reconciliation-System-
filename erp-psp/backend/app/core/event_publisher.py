from __future__ import annotations

try:
    import aioredis
except TypeError:
    import redis.asyncio as aioredis

from app.core.events import BaseEvent, EventType


class EventPublisher:
    CHANNEL_MAP = {
        EventType.RISK_ALERT: "risk.alerts",
        EventType.RECON_COMPLETED: "recon.updates",
        EventType.JOURNAL_POSTED: "ledger.posts",
    }

    def __init__(self, redis_url: str):
        self.redis = aioredis.from_url(redis_url, max_connections=20)

    async def publish(self, event: BaseEvent) -> None:
        channel = self.CHANNEL_MAP[event.event_type]
        payload = event.model_dump_json()
        assert len(payload.encode("utf-8")) < 4096, "event payload must be smaller than 4096 bytes"
        await self.redis.publish(channel, payload)

    async def close(self) -> None:
        await self.redis.aclose()
