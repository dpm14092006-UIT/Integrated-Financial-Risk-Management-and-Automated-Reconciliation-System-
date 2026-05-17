from __future__ import annotations

import os

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.dependencies import get_db
from app.core.event_publisher import EventPublisher
from app.main import app


@pytest.fixture()
def client(conn):
    def _override_db():
        yield conn

    app.dependency_overrides[get_db] = _override_db
    app.state.redis = None
    try:
        yield TestClient(app, raise_server_exceptions=False)
    finally:
        app.dependency_overrides.clear()


class FailingRedis:
    def __init__(self) -> None:
        self.publish_calls = 0

    async def publish(self, channel: str, payload: str) -> None:
        self.publish_calls += 1
        raise ConnectionError("redis unavailable in connectivity smoke test")

    async def aclose(self) -> None:
        raise ConnectionError("redis close unavailable in connectivity smoke test")


def _live_enabled() -> bool:
    return os.getenv("RUN_LIVE_CONNECTIVITY") == "1"


def _skip_unless_live() -> None:
    if not _live_enabled():
        pytest.skip("Set RUN_LIVE_CONNECTIVITY=1 to test running local services")


class TestInProcessConnectivity:
    def test_backend_health_does_not_require_auth_or_redis(self, client: TestClient) -> None:
        response = client.get("/health")

        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ok"
        assert payload["db"] == "connected"
        assert payload["redis"] in {"connected", "unavailable", "error"}

    def test_api_status_endpoint_is_reachable(self, client: TestClient) -> None:
        response = client.get("/api/v1/status")

        assert response.status_code == 200
        assert response.json() == {"status": "ok", "version": "v1"}

    @pytest.mark.asyncio
    async def test_event_publish_is_best_effort_when_redis_is_down(self) -> None:
        from app.core.events import RiskAlertEvent

        publisher = EventPublisher("redis://localhost:1/0")
        failing_redis = FailingRedis()
        publisher.redis = failing_redis

        event = RiskAlertEvent(
            transaction_id="connectivity-smoke",
            risk_score=0.99,
            risk_level="CRITICAL",
            amount=1000,
            currency="VND",
            xai_summary=[],
        )
        await publisher.publish(event)
        await publisher.publish(event)

        assert failing_redis.publish_calls == 1
        await publisher.close()


class TestLiveConnectivity:
    @pytest.mark.asyncio
    async def test_live_backend_frontend_and_ai_health(self) -> None:
        _skip_unless_live()

        backend_url = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")
        frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3001")
        ai_engine_url = os.getenv("AI_ENGINE_URL", "http://127.0.0.1:3000")

        async with httpx.AsyncClient(timeout=10.0) as client:
            backend = await client.get(f"{backend_url}/health")
            frontend = await client.get(f"{frontend_url}/api/health")
            ai_engine = await client.get(f"{ai_engine_url}/health")

        assert backend.status_code == 200
        assert backend.json()["status"] == "ok"
        assert frontend.status_code == 200
        assert frontend.json()["status"] == "ok"
        assert ai_engine.status_code == 200
        assert ai_engine.json()["status"] == "ok"

    @pytest.mark.asyncio
    async def test_live_frontend_proxy_reaches_backend_api(self) -> None:
        _skip_unless_live()

        frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3001")
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{frontend_url}/api/v1/status")

        assert response.status_code == 200
        assert response.json() == {"status": "ok", "version": "v1"}
