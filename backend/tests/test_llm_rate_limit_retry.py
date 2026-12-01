"""Groq 429: wait the short retry-after and retry the same provider once; long waits fall back."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from app.llm import wrapper
from app.llm.wrapper import _rate_limit_wait_secs, call_llm_structured


class _Out(BaseModel):
    ok: bool


class _Fake429(Exception):
    status_code = 429

    def __init__(self, msg: str = "Rate limit reached", retry_after: str | None = None):
        super().__init__(msg)
        self.response = SimpleNamespace(headers={"retry-after": retry_after} if retry_after else {})


def test_rate_limit_wait_secs_sources():
    assert _rate_limit_wait_secs(_Fake429(retry_after="4")) == 4.0
    assert _rate_limit_wait_secs(_Fake429("Please try again in 3.42s. Need more")) == 3.42
    assert _rate_limit_wait_secs(_Fake429("try again in 850ms")) == 0.85
    assert _rate_limit_wait_secs(_Fake429("try again in 1m2.5s")) is None  # daily-style: no short wait
    assert _rate_limit_wait_secs(ValueError("try again in 3s")) is None  # not a 429


def _patch(monkeypatch, groq_errors: list[Exception]):
    calls: list[str] = []

    async def fake_invoke(llm, provider_name, model_name, messages, schema, timeout):
        calls.append(provider_name)
        if provider_name == "groq" and groq_errors:
            raise groq_errors.pop(0)
        return _Out(ok=True), 10, 5, "stop"

    monkeypatch.setattr(wrapper, "llm_mode", lambda: "real")
    monkeypatch.setattr(wrapper, "_get_providers",
                        lambda max_tokens=None: [("groq", None, "g"), ("ollama", None, "o")])
    monkeypatch.setattr(wrapper, "_ainvoke_structured", fake_invoke)
    return calls


async def _call():
    return await call_llm_structured(system_prompt="s", user_prompt="u",
                                     output_schema=_Out, timeout_secs=5)


@pytest.mark.asyncio
async def test_short_429_retries_same_provider(monkeypatch):
    calls = _patch(monkeypatch, [_Fake429(retry_after="0.01")])
    result, log = await _call()
    assert result.ok and log.provider == "groq" and log.status == "success"
    assert calls == ["groq", "groq"]


@pytest.mark.asyncio
async def test_long_429_falls_back_without_waiting(monkeypatch):
    calls = _patch(monkeypatch, [_Fake429(retry_after="60")])
    t0 = time.monotonic()
    result, log = await _call()
    assert time.monotonic() - t0 < 5
    assert log.provider == "ollama"
    assert calls == ["groq", "ollama"]


@pytest.mark.asyncio
async def test_second_429_after_wait_falls_back(monkeypatch):
    calls = _patch(monkeypatch, [_Fake429(retry_after="0.01"), _Fake429(retry_after="0.01")])
    _, log = await _call()
    assert log.provider == "ollama"
    assert calls == ["groq", "groq", "ollama"]
