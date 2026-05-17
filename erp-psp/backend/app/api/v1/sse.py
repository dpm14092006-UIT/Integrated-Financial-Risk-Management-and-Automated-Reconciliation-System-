import asyncio
import time

from fastapi import APIRouter, Depends, Request
from sse_starlette.sse import EventSourceResponse

from app.core.config import get_settings
from app.core.event_subscriber import EventSubscriber
from app.core.rbac import Role, require_role


router = APIRouter(tags=["events"])

ROLE_CHANNELS = {
    Role.CFO: ["risk.alerts", "recon.updates", "ledger.posts", "transaction.imports"],
    Role.FINANCE: ["recon.updates", "ledger.posts", "transaction.imports"],
    Role.ADMIN: ["risk.alerts", "recon.updates", "ledger.posts", "transaction.imports"],
    Role.VIEWER: ["recon.updates"],
}


@router.get("/events/stream")
async def event_stream(
    request: Request,
    token_payload: dict = Depends(require_role(Role.CFO, Role.FINANCE, Role.ADMIN, Role.VIEWER)),
):
    if getattr(request.app.state, "redis", None) is None:
        async def heartbeat_only():
            while not await request.is_disconnected():
                yield {"event": "ping", "data": '{"type":"ping"}'}
                await asyncio.sleep(15)

        return EventSourceResponse(heartbeat_only())

    settings = get_settings()
    role = Role(token_payload["role"])
    channels = ROLE_CHANNELS[role]
    subscriber = EventSubscriber(settings.redis_url)

    async def generator():
        last_heartbeat = time.monotonic()
        event_iterator = subscriber.subscribe(channels).__aiter__()
        next_event_task = asyncio.create_task(event_iterator.__anext__())
        while True:
            if await request.is_disconnected():
                next_event_task.cancel()
                break

            timeout = max(0.1, 15 - (time.monotonic() - last_heartbeat))
            done, _ = await asyncio.wait({next_event_task}, timeout=timeout)
            if not done:
                yield {"event": "ping", "data": '{"type":"ping"}'}
                last_heartbeat = time.monotonic()
                continue

            try:
                event = next_event_task.result()
            except StopAsyncIteration:
                break
            next_event_task = asyncio.create_task(event_iterator.__anext__())

            if await request.is_disconnected():
                next_event_task.cancel()
                break
            yield {
                "event": event.event_type.value,
                "id": event.event_id,
                "data": event.model_dump_json(),
            }

    return EventSourceResponse(generator())
