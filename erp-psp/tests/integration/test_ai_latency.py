from __future__ import annotations

import time

import httpx
import pytest

from app.core.config import get_settings

SAMPLE_TXN = {
    "transaction_id": "LATENCY-001",
    "channel": "FIAT",
    "amount": 50000000,
    "currency": "VND",
}


async def is_bentoml_running() -> bool:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=1.0) as client:
            response = await client.get(f"{settings.bentoml_url}/health")
        return response.status_code == 200
    except Exception:
        return False


@pytest.mark.asyncio
async def test_single_prediction_latency():
    settings = get_settings()
    if not await is_bentoml_running():
        pytest.skip("BentoML service not running")

    start = time.perf_counter()
    async with httpx.AsyncClient(timeout=2.0) as client:
        response = await client.post(f"{settings.bentoml_url}/predict", json=[SAMPLE_TXN])
    elapsed_ms = (time.perf_counter() - start) * 1000

    assert response.status_code == 200
    assert elapsed_ms < 200, f"Latency {elapsed_ms:.0f}ms exceeds 200ms threshold"


@pytest.mark.asyncio
async def test_batch_prediction_latency():
    settings = get_settings()
    if not await is_bentoml_running():
        pytest.skip("BentoML service not running")

    batch = [SAMPLE_TXN] * 32
    start = time.perf_counter()
    async with httpx.AsyncClient(timeout=2.0) as client:
        response = await client.post(f"{settings.bentoml_url}/predict", json=batch)
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert response.status_code == 200
    assert elapsed_ms < 500
