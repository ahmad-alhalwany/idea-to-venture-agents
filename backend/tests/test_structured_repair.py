"""Groq gpt-oss may return tool name `functions.MarketAnalysisResult` — repair it."""

from types import SimpleNamespace

from app.agents.market_analyst import MarketAnalysisResult
from app.llm.structured_repair import (
    normalize_tool_call_name,
    repair_tool_call_names,
)
from app.llm.wrapper import _parse_structured_payload


def test_normalize_strips_functions_prefix():
    assert normalize_tool_call_name("functions.MarketAnalysisResult") == "MarketAnalysisResult"
    assert normalize_tool_call_name("MarketAnalysisResult") == "MarketAnalysisResult"
    assert normalize_tool_call_name("functions.EvaluationResult") == "EvaluationResult"


def test_repair_tool_calls_on_aimessage_shape():
    raw = SimpleNamespace(
        tool_calls=[
            {
                "name": "functions.MarketAnalysisResult",
                "args": {
                    "market_size": "unknown — no research provided",
                    "top_competitors": [
                        {"name": "Unknown", "description": "n/a", "threat": "low"}
                    ],
                    "opportunity_score": 5,
                    "key_insights": ["Insufficient live research"],
                    "recommendation": "monitor",
                },
                "id": "call_1",
                "type": "tool_call",
            }
        ],
        additional_kwargs={},
        usage_metadata={"input_tokens": 10, "output_tokens": 20},
    )
    repaired = repair_tool_call_names(raw)
    assert repaired.tool_calls[0]["name"] == "MarketAnalysisResult"


def test_parse_payload_accepts_functions_prefixed_tool_name():
    """Simulates include_raw payload where parser failed on functions.* name."""
    args = {
        "market_size": "unknown — no research provided",
        "top_competitors": [
            {"name": "Unknown", "description": "n/a", "threat": "low"}
        ],
        "opportunity_score": 5,
        "key_insights": ["Insufficient live research"],
        "recommendation": "monitor",
    }
    raw = SimpleNamespace(
        tool_calls=[
            {
                "name": "functions.MarketAnalysisResult",
                "args": args,
                "id": "call_1",
                "type": "tool_call",
            }
        ],
        additional_kwargs={},
        usage_metadata={"input_tokens": 11, "output_tokens": 22},
    )
    payload = {
        "raw": raw,
        "parsed": None,
        "parsing_error": ValueError(
            "Unknown tool type: 'functions.MarketAnalysisResult'. "
            "Available tools: MarketAnalysisResult"
        ),
    }
    result, tin, tout, finish_reason = _parse_structured_payload(payload, MarketAnalysisResult)
    assert isinstance(result, MarketAnalysisResult)
    assert result.recommendation == "monitor"
    assert tin == 11 and tout == 22
    assert finish_reason is None



def test_unsupported_claims_helper():
    from app.agents.eval_claims import unsupported_numeric_claims

    source = "A shared calendar for lab equipment. No financial forecast."
    good = "assumption: break-even within 12-18 months if adoption reaches ~30%"
    bad = "Market size is €2.5B with break-even in 14 months."
    assert unsupported_numeric_claims(good, source_text=source) == []
    assert unsupported_numeric_claims(bad, source_text=source)  # non-empty
