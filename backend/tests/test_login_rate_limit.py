"""Redis login rate-limit tests (Priority #4 Operations)."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest
import redis.asyncio as redis
from fastapi import FastAPI, HTTPException, Request

from app.core.config import get_settings
from app.core.rate_limit import enforce_login_rate_limit


pytestmark = pytest.mark.integration


@pytest.fixture
async def redis_client():
    settings = get_settings()
    client = redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=2,
    )
    try:
        await client.ping()
    except Exception as exc:
        await client.aclose()
        pytest.skip(f"Redis not available: {exc}")
    yield client
    await client.aclose()


def _request_with_redis(redis_client, ip: str = "203.0.113.10") -> Request:
    app = FastAPI()
    app.state.redis = redis_client
    scope = {
        "type": "http",
        "app": app,
        "client": (ip, 12345),
        "method": "POST",
        "path": "/auth/login",
        "headers": [],
        "query_string": b"",
        "server": ("test", 80),
        "scheme": "http",
    }
    return Request(scope)


@pytest.mark.asyncio
async def test_login_rate_limit_blocks_after_user_threshold(redis_client):
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    email = f"attacker_{suffix}@rate.test"
    # isolate keys
    await redis_client.delete(f"rl:login:user:{email}")
    await redis_client.delete("rl:login:ip:203.0.113.10")

    req = _request_with_redis(redis_client)
    # stay under IP limit; hit user limit
    for _ in range(settings.login_rate_limit_user):
        await enforce_login_rate_limit(req, email, fail_closed=True)

    with pytest.raises(HTTPException) as exc:
        await enforce_login_rate_limit(req, email, fail_closed=True)
    assert exc.value.status_code == 429
    assert "Retry-After" in exc.value.headers


@pytest.mark.asyncio
async def test_login_rate_limit_fail_open_when_redis_errors():
    app = FastAPI()
    broken = AsyncMock()
    broken.incr.side_effect = ConnectionError("redis down")
    app.state.redis = broken
    scope = {
        "type": "http",
        "app": app,
        "client": ("198.51.100.1", 1),
        "method": "POST",
        "path": "/auth/login",
        "headers": [],
        "query_string": b"",
        "server": ("test", 80),
        "scheme": "http",
    }
    req = Request(scope)
    # development-style fail-open: no raise
    await enforce_login_rate_limit(req, "anyone@test.dev", fail_closed=False)


@pytest.mark.asyncio
async def test_login_rate_limit_fail_closed_when_redis_errors():
    app = FastAPI()
    broken = AsyncMock()
    broken.incr.side_effect = ConnectionError("redis down")
    app.state.redis = broken
    scope = {
        "type": "http",
        "app": app,
        "client": ("198.51.100.2", 1),
        "method": "POST",
        "path": "/auth/login",
        "headers": [],
        "query_string": b"",
        "server": ("test", 80),
        "scheme": "http",
    }
    req = Request(scope)
    with pytest.raises(HTTPException) as exc:
        await enforce_login_rate_limit(req, "anyone@test.dev", fail_closed=True)
    assert exc.value.status_code == 503
