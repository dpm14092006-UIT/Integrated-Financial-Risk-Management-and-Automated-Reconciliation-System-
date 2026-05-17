from __future__ import annotations

import json
from collections.abc import AsyncGenerator

try:
    import aioredis
except TypeError:
    import redis.asyncio as aioredis

from app.core.events import BaseEvent, EventType, JournalPostedEvent, ReconciliationEvent, RiskAlertEvent, TransactionImportEvent


EVENT_CLASS_MAP = {
    EventType.RISK_ALERT: RiskAlertEvent,
    EventType.RECON_COMPLETED: ReconciliationEvent,
    EventType.JOURNAL_POSTED: JournalPostedEvent,
    EventType.TRANSACTION_IMPORT: TransactionImportEvent,
}


class EventSubscriber:
    def __init__(self, redis_url: str):
        self.redis = aioredis.from_url(redis_url)

    async def subscribe(self, channels: list[str]) -> AsyncGenerator[BaseEvent, None]:
        pubsub = self.redis.pubsub()
        await pubsub.subscribe(*channels)
        try:
            async for message in pubsub.listen():
                if message["type"] == "message":
                    raw_data = message["data"]
                    if isinstance(raw_data, bytes):
                        raw_data = raw_data.decode("utf-8")
                    data = json.loads(raw_data)
                    yield parse_event(data)
        finally:
            await pubsub.unsubscribe(*channels)
            await pubsub.close()
            await self.redis.aclose()


def parse_event(data: dict) -> BaseEvent:
    event_type = EventType(data["event_type"])
    event_class = EVENT_CLASS_MAP.get(event_type)
    if event_class is None:
        return BaseEvent(**data)
    return event_class(**data)
