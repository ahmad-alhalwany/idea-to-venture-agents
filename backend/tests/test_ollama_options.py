"""Ollama provider: bounded output, 8k context, optional CPU-only (num_gpu=0)."""

import pytest

from app.core.config import get_settings
from app.llm.wrapper import _get_providers


def _ollama(monkeypatch, **env):
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("OLLAMA_CHAT_MODEL", "llama3.2")
    monkeypatch.delenv("OLLAMA_NUM_GPU", raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    providers = dict((name, llm) for name, llm, _ in _get_providers())
    return providers["ollama"]


def test_defaults_cap_output_and_widen_context(monkeypatch):
    llm = _ollama(monkeypatch)
    assert llm.num_predict == 2048  # never unbounded
    assert llm.num_ctx == 8192
    # code default: Ollama decides (checked on the field; a local .env may set OLLAMA_NUM_GPU=0)
    from app.core.config import Settings
    assert Settings.model_fields["ollama_num_gpu"].default is None


def test_num_gpu_zero_forces_cpu(monkeypatch):
    assert _ollama(monkeypatch, OLLAMA_NUM_GPU="0").num_gpu == 0


def test_explicit_max_tokens_wins(monkeypatch):
    monkeypatch.setenv("OLLAMA_CHAT_MODEL", "llama3.2")
    get_settings.cache_clear()
    llm = dict((n, l) for n, l, _ in _get_providers(max_tokens=512))["ollama"]
    assert llm.num_predict == 512
