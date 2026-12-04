"""Fallback order comes from LLM_PROVIDERS; a provider without credentials drops out by itself."""

import pytest

from app.core.config import get_settings
from app.llm.wrapper import _get_providers, _structured_method_kwargs, configured_provider_chain

ALL_KEYS = {
    "GROQ_API_KEY": "gsk_test", "OPENROUTER_API_KEY": "or_test",
    "CLOUDFLARE_ACCOUNT_ID": "acc123", "CLOUDFLARE_API_TOKEN": "cf_test",
    "GEMINI_API_KEY": "gm_test", "OLLAMA_CHAT_MODEL": "llama3.2",
}


@pytest.fixture
def env(monkeypatch):
    def _set(**values):
        for k, v in {**ALL_KEYS, **values}.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()
    yield _set
    get_settings.cache_clear()


def _names():
    return [name for name, _, _ in _get_providers()]


def test_order_follows_llm_providers(env):
    env(LLM_PROVIDERS="cloudflare, ollama,groq")
    assert _names() == ["cloudflare", "ollama", "groq"]
    assert configured_provider_chain() == ["cloudflare", "ollama", "groq"]


def test_default_order_puts_free_cloud_providers_after_groq(env):
    env()
    assert _names() == ["groq", "openrouter", "cloudflare", "gemini", "ollama"]


def test_provider_without_credentials_is_skipped(env):
    env(OPENROUTER_API_KEY="", CLOUDFLARE_API_TOKEN="")  # cloudflare needs both id and token
    assert _names() == ["groq", "gemini", "ollama"]


def test_unknown_and_duplicate_names_are_ignored(env):
    env(LLM_PROVIDERS="groq,mistral,groq,ollama")
    assert _names() == ["groq", "ollama"]


def test_openai_compatible_providers_are_wired_for_structured_output(env):
    env(LLM_PROVIDERS="openrouter,cloudflare")
    by_name = {name: (llm, model) for name, llm, model in _get_providers()}
    or_llm, or_model = by_name["openrouter"]
    cf_llm, cf_model = by_name["cloudflare"]
    assert str(or_llm.openai_api_base) == "https://openrouter.ai/api/v1"
    assert str(cf_llm.openai_api_base) == "https://api.cloudflare.com/client/v4/accounts/acc123/ai/v1"
    assert or_model.endswith(":free") and cf_model.startswith("@cf/")
    for name, (llm, _) in by_name.items():
        assert llm.temperature == 0 and llm.max_retries == 0, name
        assert _structured_method_kwargs(name, "m") == {"method": "json_schema"}
