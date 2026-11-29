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
import sys

import pytest

from app.core.config import get_settings

# Windows: نفس الإصلاح الذي في run.py
# psycopg3 async لا يعمل مع ProactorEventLoop
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@pytest.fixture(autouse=True)
def _clear_settings_cache_between_tests():
    """
    Pydantic Settings is lru_cached — clear before/after every test so
    monkeypatch.setenv("LLM_MODE", ...) is actually re-read.
    """
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
