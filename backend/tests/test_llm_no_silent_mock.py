"""Real mode must not return [MOCK] when every provider fails."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.llm.wrapper import LLMAllProvidersFailed, call_llm_structured, llm_mode


class TinyOut(BaseModel):
    note: str = Field(default="x")
    recommendation: str = "ready"


@pytest.mark.asyncio
async def test_real_mode_all_providers_fail_raises_no_mock(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("LLM_MODE", "real")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("OLLAMA_CHAT_MODEL", "")
    get_settings.cache_clear()

    assert llm_mode() == "real"

    with pytest.raises(LLMAllProvidersFailed) as ei:
        await call_llm_structured(
            system_prompt="sys",
            user_prompt="user",
            output_schema=TinyOut,
            timeout_secs=5,
            mock_title="should-not-mock",
        )

    assert "MOCK" not in str(ei.value)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_explicit_mock_mode_returns_mock_provider(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("LLM_MODE", "mock")
    get_settings.cache_clear()

    from app.agents.intake import IntakeResult

    result, log = await call_llm_structured(
        system_prompt="sys",
        user_prompt="user",
        output_schema=IntakeResult,
        mock_title="Demo idea",
    )
    assert log.provider == "mock"
    assert "[MOCK]" in result.readiness_notes
    get_settings.cache_clear()
