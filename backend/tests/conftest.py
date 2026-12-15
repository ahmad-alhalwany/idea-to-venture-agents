"""
Pytest Configuration & Shared Fixtures
========================================

asyncio_mode = auto (في pytest.ini) → كل الـ tests تعمل as async تلقائياً.

الـ fixtures هنا مشتركة بين كل الـ test files.

Isolation rule (Priority #4):
    Never set os.environ["LLM_MODE"] (or other LLM keys) permanently in tests.
    Always use monkeypatch.setenv(...) so values are restored after each test
    and cannot leak into a later shell / API process.
"""

from __future__ import annotations

import asyncio
import os
import sys

import pytest

from app.core.config import get_settings

# Windows: نفس الإصلاح الذي في run.py
# psycopg3 async لا يعمل مع ProactorEventLoop
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


# Process env beats .env in pydantic-settings, so "" here hides the developer's real keys
OFFLINE_LLM_ENV = {
    "LLM_MODE": "mock",
    "GROQ_API_KEY": "", "GEMINI_API_KEY": "", "OPENROUTER_API_KEY": "",
    "CLOUDFLARE_ACCOUNT_ID": "", "CLOUDFLARE_API_TOKEN": "",
    "OLLAMA_CHAT_MODEL": "", "LANGFUSE_PUBLIC_KEY": "", "LANGFUSE_SECRET_KEY": "",
    # Not a production secret. Keeps HMAC tests off the developer .env key.
    "GUARDRAIL_HASH_KEY": "test-only-guardrail-hash-key",
}
_offline_env = pytest.MonkeyPatch()


def real_evals_enabled() -> bool:
    return os.getenv("RUN_REAL_EVALS") == "1"


def pytest_configure(config: pytest.Config) -> None:
    """Tests and evals never spend real quota unless RUN_REAL_EVALS=1 (before eval modules read keys)."""
    if real_evals_enabled():
        return
    for key, value in OFFLINE_LLM_ENV.items():
        _offline_env.setenv(key, value)
    _offline_env.delenv("OLLAMA_AVAILABLE", raising=False)
    get_settings.cache_clear()


def pytest_unconfigure(config: pytest.Config) -> None:
    _offline_env.undo()


@pytest.fixture(autouse=True)
def _clear_settings_cache_between_tests():
    """
    Pydantic Settings is lru_cached — clear before/after every test so
    monkeypatch.setenv("LLM_MODE", ...) is actually re-read.
    """
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
