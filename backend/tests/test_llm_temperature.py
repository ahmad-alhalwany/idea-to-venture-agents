"""Structured-output agents must run near-deterministic: temperature 0-0.2 on every provider."""

import ast
import pathlib

import pytest

from app.core.config import get_settings
from app.llm.wrapper import _get_providers

AGENTS = pathlib.Path(__file__).resolve().parents[1] / "app" / "agents"
MAX_TEMPERATURE = 0.2


def test_every_provider_in_the_chain_is_low_temperature(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("OLLAMA_CHAT_MODEL", "llama3.2")
    get_settings.cache_clear()
    providers = _get_providers()
    assert {"groq", "ollama"} <= {name for name, _, _ in providers}
    for name, llm, _ in providers:
        assert 0 <= llm.temperature <= MAX_TEMPERATURE, (name, llm.temperature)


@pytest.mark.parametrize("path", sorted(AGENTS.glob("*.py")), ids=lambda p: p.name)
def test_agents_only_call_llms_through_the_shared_wrapper(path):
    """An agent building its own chat model would bypass the temperature guarantee."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not names & {"ChatGroq", "ChatOllama", "ChatGoogleGenerativeAI", "ChatOpenAI"}
