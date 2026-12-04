"""Token usage extraction + estimated EUR cost (Bug: tokens/cost were always 0)."""

from types import SimpleNamespace

from app.llm.pricing import estimate_cost_eur, extract_token_usage


def test_extract_usage_from_usage_metadata():
    raw = SimpleNamespace(
        usage_metadata={"input_tokens": 120, "output_tokens": 45},
        response_metadata={},
    )
    assert extract_token_usage(raw) == (120, 45)


def test_extract_usage_from_groq_token_usage_shape():
    """Groq/OpenAI shape: prompt_tokens + completion_tokens."""
    raw = SimpleNamespace(
        usage_metadata=None,
        response_metadata={
            "token_usage": {
                "prompt_tokens": 200,
                "completion_tokens": 80,
                "total_tokens": 280,
            }
        },
    )
    assert extract_token_usage(raw) == (200, 80)


def test_extract_usage_empty():
    assert extract_token_usage(None) == (0, 0)
    assert extract_token_usage(SimpleNamespace()) == (0, 0)


def test_estimate_cost_uses_model_table():
    cost = estimate_cost_eur("openai/gpt-oss-20b", tokens_in=1_000_000, tokens_out=0)
    assert cost == 0.10  # 1M input tokens at table rate


def test_default_provider_models_are_priced():
    """A default model missing from the table would silently cost at the 'default' rate."""
    from app.core.config import Settings
    from app.llm.pricing import MODEL_PRICE_EUR_PER_1M
    for field in ("groq_model", "gemini_model", "openrouter_model", "cloudflare_model"):
        assert Settings.model_fields[field].default in MODEL_PRICE_EUR_PER_1M, field
    assert estimate_cost_eur("gemini-3.8-flash", 1_000_000, 1_000_000) == 9.0


def test_estimate_cost_default_model():
    cost = estimate_cost_eur("unknown-model-xyz", tokens_in=1_000_000, tokens_out=1_000_000)
    assert cost == 0.50  # default 0.10 in + 0.40 out
