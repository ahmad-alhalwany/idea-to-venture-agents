"""Cloud providers must not retry inside the client: a 429/503 would otherwise eat the
whole per-call timeout before the wrapper falls back (seen: Gemini waited 45s on a 429)."""

from app.core.config import get_settings
from app.llm.wrapper import _get_providers


def test_cloud_providers_do_not_retry_internally(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    get_settings.cache_clear()
    try:
        providers = {name: llm for name, llm, _ in _get_providers()}
        assert {"groq", "gemini"} <= providers.keys()
        for name in ("groq", "gemini"):
            assert providers[name].max_retries == 0, name
    finally:
        get_settings.cache_clear()
