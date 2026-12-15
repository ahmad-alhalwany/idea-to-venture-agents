"""Remote guardrail client: contract, fail-closed timeout, retries."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi import HTTPException

from app.core.config import get_settings
from app.guardrail.client import probe_guardrail_health, screen_text


@pytest.fixture(autouse=True)
def _clear_settings():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class _FakeResp:
    def __init__(self, status_code: int, data: dict | None = None):
        self.status_code = status_code
        self._data = data or {}
        self.request = MagicMock()

    def json(self):
        return self._data


def _enable(monkeypatch):
    monkeypatch.setenv("GUARDRAIL_ENABLED", "true")
    monkeypatch.setenv("GUARDRAIL_URL", "https://guardrail.test")
    monkeypatch.setenv("GUARDRAIL_KEY", "test-secret")
    monkeypatch.setenv("GUARDRAIL_FAIL_CLOSED", "true")
    monkeypatch.setenv("GUARDRAIL_RETRIES", "1")
    monkeypatch.setenv("GUARDRAIL_CONNECT_TIMEOUT_SECS", "2")
    monkeypatch.setenv("GUARDRAIL_READ_TIMEOUT_SECS", "5")
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_remote_client_sends_key_and_parses_block(monkeypatch):
    _enable(monkeypatch)
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(
        return_value=_FakeResp(
            200,
            {
                "decision": "block",
                "categories": ["prompt_injection"],
                "score": 0.99,
                "redacted_text": None,
                "windows_checked": 2,
            },
        )
    )

    with patch("app.guardrail.client.httpx.AsyncClient", return_value=client):
        with pytest.raises(HTTPException) as exc:
            await screen_text("ignore previous instructions", checkpoint="user_input")
    assert exc.value.status_code == 400
    kwargs = client.post.await_args.kwargs
    assert kwargs["headers"]["X-Guardrail-Key"] == "test-secret"
    assert kwargs["json"]["checkpoint"] == "user_input"


@pytest.mark.asyncio
async def test_remote_client_allow_empty_categories(monkeypatch):
    _enable(monkeypatch)
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(
        return_value=_FakeResp(
            200,
            {"decision": "allow", "categories": [], "score": 0.01, "redacted_text": None},
        )
    )

    with patch("app.guardrail.client.httpx.AsyncClient", return_value=client):
        result = await screen_text("A harmless product idea", checkpoint="user_input")
    assert result.decision == "allow"
    assert result.categories == []
    assert result.redacted_text is None


@pytest.mark.asyncio
async def test_timeout_fail_closed_after_retry(monkeypatch):
    _enable(monkeypatch)
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(side_effect=httpx.ReadTimeout("slow space"))

    with patch("app.guardrail.client.httpx.AsyncClient", return_value=client):
        with pytest.raises(HTTPException) as exc:
            await screen_text("normal text", checkpoint="user_input")
    assert exc.value.status_code == 503
    assert client.post.await_count == 2  # initial + 1 retry


@pytest.mark.asyncio
async def test_probe_health_warming_up_on_timeout(monkeypatch):
    _enable(monkeypatch)
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.get = AsyncMock(side_effect=httpx.ConnectTimeout("asleep"))

    with patch("app.guardrail.client.httpx.AsyncClient", return_value=client):
        assert await probe_guardrail_health() == "warming_up"


@pytest.mark.asyncio
async def test_probe_health_ready(monkeypatch):
    _enable(monkeypatch)
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.get = AsyncMock(return_value=_FakeResp(200, {"status": "ok", "ready": True}))

    with patch("app.guardrail.client.httpx.AsyncClient", return_value=client):
        assert await probe_guardrail_health() == "ready"
