"""
Estimated LLM cost (EUR) from published list prices.
Free tiers still get a non-zero estimate for ops dashboards.
"""

from __future__ import annotations

# EUR per 1M tokens — rough list-price estimates (not invoices).
MODEL_PRICE_EUR_PER_1M: dict[str, dict[str, float]] = {
    "openai/gpt-oss-20b": {"input": 0.10, "output": 0.50},
    "llama-3.1-8b-instant": {"input": 0.05, "output": 0.08},
    "llama-3.3-70b-versatile": {"input": 0.59, "output": 0.79},
    "gemini-1.5-flash": {"input": 0.075, "output": 0.30},
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
    # Standard rate from 2027-01-01 (intro rate until 2026-12-31 is half: 0.75 / 3.75)
    "gemini-3.8-flash": {"input": 1.50, "output": 7.50},
    # OpenRouter ':free' variants have no paid list price
    "nvidia/nemotron-3.5-super-vl:free": {"input": 0.0, "output": 0.0},
    # Workers AI: 26,668 / 204,805 neurons per 1M tokens at $0.011 per 1,000 neurons (beyond the free 10k/day)
    "@cf/meta/llama-3.3-70b-instruct-fp8-fast": {"input": 0.29, "output": 2.25},
    "default": {"input": 0.10, "output": 0.40},
}


def estimate_cost_eur(model: str, tokens_in: int, tokens_out: int) -> float:
    """Return estimated EUR cost from token counts and the pricing table."""
    key = (model or "").strip()
    rates = MODEL_PRICE_EUR_PER_1M.get(key) or MODEL_PRICE_EUR_PER_1M["default"]
    cost = (
        int(tokens_in or 0) * rates["input"]
        + int(tokens_out or 0) * rates["output"]
    ) / 1_000_000
    return round(cost, 6)


def extract_token_usage(raw_message: object | None) -> tuple[int, int]:
    """
    Read prompt/completion tokens from a LangChain AIMessage (or compatible).

    Prefers usage_metadata (LangChain standard), then response_metadata
    token_usage / usage (OpenAI/Groq shape: prompt_tokens, completion_tokens).
    """
    if raw_message is None:
        return 0, 0

    usage = getattr(raw_message, "usage_metadata", None) or {}
    if isinstance(usage, dict) and (
        usage.get("input_tokens") is not None or usage.get("output_tokens") is not None
    ):
        return (
            int(usage.get("input_tokens") or 0),
            int(usage.get("output_tokens") or 0),
        )

    meta = getattr(raw_message, "response_metadata", None) or {}
    if not isinstance(meta, dict):
        return 0, 0

    token_usage = meta.get("token_usage") or meta.get("usage") or {}
    if not isinstance(token_usage, dict):
        return 0, 0

    tokens_in = (
        token_usage.get("prompt_tokens")
        if token_usage.get("prompt_tokens") is not None
        else token_usage.get("input_tokens")
    )
    tokens_out = (
        token_usage.get("completion_tokens")
        if token_usage.get("completion_tokens") is not None
        else token_usage.get("output_tokens")
    )
    return int(tokens_in or 0), int(tokens_out or 0)
