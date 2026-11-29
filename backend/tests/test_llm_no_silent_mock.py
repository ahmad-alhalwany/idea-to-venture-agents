"""Real mode must never return [MOCK] — wrapper + all five agents."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import BaseModel, Field

from app.agents.business_case import BusinessCaseResult
from app.agents.critic import CriticResult
from app.agents.evaluator import EvaluationResult
from app.agents.intake import IntakeResult
from app.agents.market_analyst import MarketAnalysisResult, MarketSearchQueries
from app.core.config import get_settings
from app.llm.wrapper import LLMAllProvidersFailed, call_llm_structured, llm_mode

AGENTS_DIR = Path(__file__).resolve().parents[1] / "app" / "agents"

AGENT_SCHEMAS = [
    ("intake", IntakeResult),
    ("evaluator", EvaluationResult),
    ("market", MarketAnalysisResult),
    ("market_queries", MarketSearchQueries),
    ("business_case", BusinessCaseResult),
    ("critic", CriticResult),
]


class TinyOut(BaseModel):
    note: str = Field(default="x")
    recommendation: str = "ready"


@pytest.fixture(autouse=True)
def _clear_settings():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_real_mode_all_providers_fail_raises_no_mock(monkeypatch):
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
    assert "refusing silent mock" in str(ei.value).lower() or "no providers" in str(ei.value).lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("name,schema", AGENT_SCHEMAS, ids=[n for n, _ in AGENT_SCHEMAS])
async def test_each_agent_schema_real_mode_never_mocks(monkeypatch, name, schema):
    """
    Priority #4: كل agent schema عبر الـ wrapper — فشل المزودين ≠ mock.
    """
    monkeypatch.setenv("LLM_MODE", "real")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("OLLAMA_CHAT_MODEL", "")
    get_settings.cache_clear()

    with pytest.raises(LLMAllProvidersFailed):
        result, log = await call_llm_structured(
            system_prompt="sys",
            user_prompt="user",
            output_schema=schema,
            timeout_secs=5,
            mock_title="no-mock",
        )
        # لو رجع بدون raise — ممنوع يكون mock
        assert log.provider != "mock", f"{name} returned mock in real mode"
        assert "[MOCK]" not in str(result.model_dump())


@pytest.mark.asyncio
async def test_explicit_mock_mode_returns_mock_provider(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "mock")
    get_settings.cache_clear()

    result, log = await call_llm_structured(
        system_prompt="sys",
        user_prompt="user",
        output_schema=IntakeResult,
        mock_title="Demo idea",
    )
    assert log.provider == "mock"
    assert "[MOCK]" in result.readiness_notes


def test_agent_modules_never_import_call_llm_mock_directly():
    """Agents must go through call_llm_structured only — no private mock path."""
    offenders: list[str] = []
    for path in AGENTS_DIR.glob("*.py"):
        if path.name.startswith("_"):
            continue
        text = path.read_text(encoding="utf-8")
        if "call_llm_mock" in text:
            offenders.append(path.name)
    assert offenders == [], f"Agents must not call call_llm_mock: {offenders}"
