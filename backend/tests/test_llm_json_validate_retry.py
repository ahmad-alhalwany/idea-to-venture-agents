"""Groq json_validate_failed (400) is random: retry the same provider once before falling back.
Demo finding: Groq returned it on an Intake run and the chain dropped straight to Gemini/Ollama."""

from __future__ import annotations

import pytest

from app.llm.structured_repair import is_structured_parse_error
from tests.test_llm_rate_limit_retry import _call, _patch

# Groq's error text as stored in llm_calls during the demo
GROQ_JSON_400 = (
    "Error code: 400 - {'error': {'message': \"Failed to validate JSON. Please adjust your prompt. "
    "See 'failed_generation' for more details.\", 'type': 'invalid_request_error', "
    "'code': 'json_validate_failed'}}"
)


class _FakeBadRequest(Exception):
    status_code = 400


def test_json_validate_failed_is_retryable_but_other_400s_are_not():
    assert is_structured_parse_error(_FakeBadRequest(GROQ_JSON_400))
    assert not is_structured_parse_error(_FakeBadRequest("Error code: 400 - model_not_found"))


@pytest.mark.asyncio
async def test_json_validate_failed_retries_same_provider_once(monkeypatch):
    calls = _patch(monkeypatch, [_FakeBadRequest(GROQ_JSON_400)])
    result, log = await _call()
    assert result.ok and log.provider == "groq" and log.status == "success"
    assert calls == ["groq", "groq"]


@pytest.mark.asyncio
async def test_json_validate_failed_twice_then_falls_back(monkeypatch):
    calls = _patch(monkeypatch, [_FakeBadRequest(GROQ_JSON_400), _FakeBadRequest(GROQ_JSON_400)])
    result, log = await _call()
    assert log.provider == "ollama" and log.status == "fallback_used"
    assert calls == ["groq", "groq", "ollama"]
