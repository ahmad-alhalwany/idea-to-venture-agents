"""Tests never read the developer's real provider keys from .env unless RUN_REAL_EVALS=1."""

import pytest

from app.core.config import get_settings
from app.llm.wrapper import configured_provider_chain, llm_mode
from tests.conftest import real_evals_enabled


@pytest.mark.skipif(real_evals_enabled(), reason="RUN_REAL_EVALS=1 keeps real keys on purpose")
def test_suite_runs_mock_with_no_provider_keys():
    s = get_settings()
    assert llm_mode() == "mock"
    assert not (s.groq_api_key or s.gemini_api_key or s.openrouter_api_key or s.cloudflare_api_token)
    assert configured_provider_chain() == []  # even LLM_MODE=real would find nothing to call
