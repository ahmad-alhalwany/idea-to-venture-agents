"""Truncated JSON and missing-field structured output must surface clear errors."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.agents.market_analyst import MarketAnalysisResult
from app.llm.wrapper import StructuredOutputError, _parse_structured_payload


def _payload(content: str, *, finish_reason: str | None = None):
    from types import SimpleNamespace

    raw = SimpleNamespace(
        content=content,
        response_metadata={"finish_reason": finish_reason} if finish_reason else {},
        usage_metadata={"input_tokens": 5, "output_tokens": 9},
        tool_calls=[],
        additional_kwargs={},
    )
    return {"raw": raw, "parsed": None, "parsing_error": None}


def test_alias_market_size_estimate_accepted():
    """Groq often renames market_size → market_size_estimate."""
    data = {
        "market_size_estimate": "~€400M Europe",
        "is_assumption": True,
        "top_competitors": [{"name": "DATEV", "description": "DACH", "threat": "high"}],
        "opportunity_score": 7,
        "key_insights": ["Niche workshops underserved"],
        "recommendation": "invest",
    }
    result = MarketAnalysisResult.model_validate(data)
    assert result.market_size.startswith("~€400M")
    assert result.market_size_is_assumption is True


def test_truncated_json_raises_structured_error_with_raw():
    truncated = (
        '{"market_size_estimate": "€10–12M annual revenue potential in Germany '
        '(≈30k workshops × €30/month subscri'
    )
    with pytest.raises(StructuredOutputError) as ei:
        _parse_structured_payload(_payload(truncated, finish_reason="length"), MarketAnalysisResult)

    err = ei.value
    assert err.finish_reason == "length"
    assert err.raw_text and "workshops" in err.raw_text
    assert "truncated" in str(err).lower() or "JSON decode" in str(err)


def test_missing_required_field_raises_with_validation_detail():
    incomplete = {
        "market_size": "~€100M",
        # opportunity_score missing
        "recommendation": "monitor",
    }
    raw = __import__("json").dumps(incomplete)
    with pytest.raises(StructuredOutputError) as ei:
        _parse_structured_payload(_payload(raw, finish_reason="stop"), MarketAnalysisResult)

    err = ei.value
    assert err.validation_error
    assert "opportunity_score" in err.validation_error


def test_direct_validation_error_still_typed():
    with pytest.raises(ValidationError):
        MarketAnalysisResult.model_validate({"recommendation": "invest"})
