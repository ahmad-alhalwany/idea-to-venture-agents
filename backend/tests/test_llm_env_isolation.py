"""LLM_MODE must be set via monkeypatch.setenv — never leak via os.environ."""

from __future__ import annotations

import os

from app.core.config import get_settings
from app.llm.wrapper import llm_mode


def test_monkeypatch_llm_mode_restored(monkeypatch):
    before = os.environ.get("LLM_MODE")
    monkeypatch.setenv("LLM_MODE", "mock")
    get_settings.cache_clear()
    assert llm_mode() == "mock"

    # Leaving the test: pytest restores env; cache cleared by autouse conftest.
    # Simulate end-of-test restore:
    if before is None:
        monkeypatch.delenv("LLM_MODE", raising=False)
    else:
        monkeypatch.setenv("LLM_MODE", before)
    get_settings.cache_clear()

    # After restore, mode follows .env / process default — not stuck on mock
    # (unless the developer exported LLM_MODE=mock in the shell intentionally).
    assert os.environ.get("LLM_MODE") == before


def test_prefer_monkeypatch_over_os_environ_assignment(monkeypatch):
    """Document the rule: tests must not assign os.environ['LLM_MODE'] = ..."""
    monkeypatch.setenv("LLM_MODE", "real")
    get_settings.cache_clear()
    assert llm_mode() == "real"
    monkeypatch.setenv("LLM_MODE", "mock")
    get_settings.cache_clear()
    assert llm_mode() == "mock"
