"""Demo run caps + kill switch."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.core.config import get_settings
from app.demo import limits


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_kill_switch_blocks_consume(monkeypatch):
    monkeypatch.setenv("DEMO_RUNS_ENABLED", "false")
    get_settings.cache_clear()
    req = MagicMock()
    req.app.state.redis = AsyncMock()
    with pytest.raises(HTTPException) as exc:
        await limits.consume_run_quota(req, uuid.uuid4())
    assert exc.value.status_code == 503
    assert "examples" in exc.value.detail.lower() or "disabled" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_guest_cap_returns_429(monkeypatch):
    monkeypatch.setenv("DEMO_RUNS_ENABLED", "true")
    monkeypatch.setenv("DEMO_GUEST_RUNS_PER_DAY", "2")
    monkeypatch.setenv("DEMO_GLOBAL_RUNS_PER_DAY", "100")
    get_settings.cache_clear()

    redis = AsyncMock()
    # first incr guest → 3 (over limit 2)
    redis.incr = AsyncMock(side_effect=[3, 1])
    redis.expire = AsyncMock()

    req = MagicMock()
    req.app.state.redis = redis
    req.client.host = "1.2.3.4"
    req.headers = {}

    with pytest.raises(HTTPException) as exc:
        await limits.consume_run_quota(req, uuid.uuid4())
    assert exc.value.status_code == 429
    assert exc.value.headers.get("X-Demo-Mode") == "examples-only"


@pytest.mark.asyncio
async def test_global_cap_check_false_when_full(monkeypatch):
    monkeypatch.setenv("DEMO_RUNS_ENABLED", "true")
    monkeypatch.setenv("DEMO_GLOBAL_RUNS_PER_DAY", "40")
    get_settings.cache_clear()

    redis = AsyncMock()
    redis.get = AsyncMock(return_value="40")
    req = MagicMock()
    req.app.state.redis = redis

    assert await limits.check_global_cap(req) is False


def test_enforce_idea_length(monkeypatch):
    monkeypatch.setenv("DEMO_MAX_IDEA_CHARS", "30")
    get_settings.cache_clear()
    with pytest.raises(HTTPException) as exc:
        limits.enforce_idea_length("12345", "x" * 40)
    assert exc.value.status_code == 400
