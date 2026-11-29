"""
LLM Wrapper — Provider Fallback + Structured Output + Logging
==============================================================

Priority #4 (Operations):
    - Timeouts per provider
    - Fallback: Groq → Gemini → Ollama (real mode only)
    - Mock ONLY when LLM_MODE=mock (explicit) — never as silent fallback
    - Logging: every attempt can be persisted via LLMCallLog
    - Groq gpt-oss: prefer json_schema (avoids functions. tool-name bug)
    - One parse/validation retry per provider before falling through
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any, Type, TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from app.core.config import get_settings
from app.llm.pricing import estimate_cost_eur, extract_token_usage
from app.llm.structured_repair import (
    is_structured_parse_error,
    normalize_tool_call_name,
    repair_tool_call_names,
)

T = TypeVar("T", bound=BaseModel)


@dataclass
class LLMCallLog:
    provider: str
    model: str
    latency_ms: int
    status: str  # success | timeout | provider_error | fallback_used
    tokens_in: int = 0
    tokens_out: int = 0
    cost_eur: float = 0.0
    error_message: str | None = None


class LLMAllProvidersFailed(Exception):
    def __init__(self, errors: list[str], attempt_logs: list[LLMCallLog] | None = None):
        self.errors = errors
        self.attempt_logs = attempt_logs or []
        super().__init__(f"All LLM providers failed: {'; '.join(errors)}")


def llm_mode() -> str:
    mode = (get_settings().llm_mode or "real").strip().lower()
    return "mock" if mode == "mock" else "real"


def configured_provider_chain() -> list[str]:
    """Names that would be attempted in real mode (for startup log)."""
    s = get_settings()
    names: list[str] = []
    if s.groq_api_key:
        names.append("groq")
    if s.gemini_api_key:
        names.append("gemini")
    if (s.ollama_chat_model or "").strip():
        names.append("ollama")
    return names


def _structured_method_kwargs(provider_name: str, model_name: str) -> dict[str, Any]:
    """
    Avoid Groq function_calling for gpt-oss: it may return tool names as
    `functions.SchemaName` which breaks PydanticToolsParser.

    Prefer json_schema when the installed langchain-groq supports it;
    otherwise json_mode (no tool names). Ollama uses json_mode.
    """
    if provider_name == "groq":
        import inspect

        from langchain_groq import ChatGroq

        params = inspect.signature(ChatGroq.with_structured_output).parameters
        method_ann = str(params.get("method").annotation) if "method" in params else ""
        if "json_schema" in method_ann:
            return {"method": "json_schema", "strict": True}
        return {"method": "json_mode"}
    if provider_name == "ollama":
        return {"method": "json_mode"}
    return {}


def _get_providers() -> list[tuple[str, BaseChatModel, str]]:
    """Build live provider list from current settings (not import-time snapshot)."""
    s = get_settings()
    providers: list[tuple[str, BaseChatModel, str]] = []

    if s.groq_api_key:
        try:
            from langchain_groq import ChatGroq

            model = (s.groq_model or "openai/gpt-oss-20b").strip()
            providers.append(
                (
                    "groq",
                    ChatGroq(
                        api_key=s.groq_api_key,
                        model=model,
                        temperature=0,
                        max_retries=0,
                    ),
                    model,
                )
            )
        except ImportError:
            pass

    if s.gemini_api_key:
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI

            model = (s.gemini_model or "gemini-1.5-flash").strip()
            providers.append(
                (
                    "gemini",
                    ChatGoogleGenerativeAI(
                        google_api_key=s.gemini_api_key,
                        model=model,
                        temperature=0,
                    ),
                    model,
                )
            )
        except ImportError:
            pass

    ollama_model = (s.ollama_chat_model or "").strip()
    if ollama_model:
        try:
            from langchain_ollama import ChatOllama

            providers.append(
                (
                    "ollama",
                    ChatOllama(
                        base_url=s.ollama_base_url,
                        model=ollama_model,
                        temperature=0,
                    ),
                    ollama_model,
                )
            )
        except ImportError:
            pass

    return providers


def _parse_structured_payload(
    payload: Any,
    output_schema: Type[T],
) -> tuple[T, int, int]:
    """
    Unpack include_raw payload; repair functions.* tool names; validate schema.
    Returns (parsed_model, tokens_in, tokens_out).
    """
    if not isinstance(payload, dict):
        if isinstance(payload, output_schema):
            return payload, 0, 0
        return output_schema.model_validate(payload), 0, 0

    raw = payload.get("raw")
    parsed = payload.get("parsed")
    parsing_error = payload.get("parsing_error")

    if parsed is not None:
        tokens_in, tokens_out = extract_token_usage(raw)
        if isinstance(parsed, output_schema):
            return parsed, tokens_in, tokens_out
        return output_schema.model_validate(parsed), tokens_in, tokens_out

    # Parser failed — often Unknown tool type: 'functions.X'
    if raw is not None:
        repaired = repair_tool_call_names(raw)
        tool_calls = getattr(repaired, "tool_calls", None) or []
        for tc in tool_calls:
            args = tc.get("args") if isinstance(tc, dict) else getattr(tc, "args", None)
            name = tc.get("name") if isinstance(tc, dict) else getattr(tc, "name", "")
            if args is not None and normalize_tool_call_name(str(name or "")) == output_schema.__name__:
                tokens_in, tokens_out = extract_token_usage(raw)
                return output_schema.model_validate(args), tokens_in, tokens_out

        # additional_kwargs function arguments (OpenAI shape)
        additional = getattr(repaired, "additional_kwargs", None) or {}
        for tc in additional.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            fname = normalize_tool_call_name(str(fn.get("name") or tc.get("name") or ""))
            if fname != output_schema.__name__:
                continue
            import json

            raw_args = fn.get("arguments") or "{}"
            data = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            tokens_in, tokens_out = extract_token_usage(raw)
            return output_schema.model_validate(data), tokens_in, tokens_out

    err = parsing_error or "structured output parse failed"
    raise ValueError(str(err))


async def _ainvoke_structured(
    llm: BaseChatModel,
    provider_name: str,
    model_name: str,
    messages: list,
    output_schema: Type[T],
    timeout_secs: int,
) -> tuple[T, int, int]:
    method_kwargs = _structured_method_kwargs(provider_name, model_name)
    try:
        structured_llm = llm.with_structured_output(
            output_schema,
            include_raw=True,
            **method_kwargs,
        )
    except TypeError:
        # Older bindings may reject strict= / unknown method — degrade gracefully
        method_kwargs.pop("strict", None)
        if method_kwargs.get("method") == "json_schema":
            method_kwargs["method"] = "json_mode"
        structured_llm = llm.with_structured_output(
            output_schema,
            include_raw=True,
            **method_kwargs,
        )
    payload = await asyncio.wait_for(
        structured_llm.ainvoke(messages),
        timeout=timeout_secs,
    )
    return _parse_structured_payload(payload, output_schema)


async def call_llm_structured(
    system_prompt: str,
    user_prompt: str,
    output_schema: Type[T],
    timeout_secs: int = 30,
    *,
    mock_title: str = "idea",
) -> tuple[T, LLMCallLog]:
    """
    Structured LLM call.
    - LLM_MODE=mock → call_llm_mock only (explicit)
    - LLM_MODE=real → Groq → Gemini → Ollama; on total failure raise
      LLMAllProvidersFailed (no silent mock).
    - Per provider: one parse/validation retry with a correction hint.
    """
    mode = llm_mode()
    if mode == "mock":
        return await call_llm_mock(output_schema=output_schema, title=mock_title)

    # Hard rule: real mode never returns mock — even if every provider dies.
    messages: list = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]

    providers = _get_providers()
    if not providers:
        raise LLMAllProvidersFailed(
            [
                "no providers configured (set GROQ_API_KEY / GEMINI_API_KEY / OLLAMA_CHAT_MODEL); "
                f"llm_mode={mode} (refusing silent mock)"
            ],
            attempt_logs=[],
        )

    errors: list[str] = []
    attempt_logs: list[LLMCallLog] = []

    for i, (provider_name, llm, model_name) in enumerate(providers):
        is_fallback = i > 0
        t0 = time.monotonic()
        try:
            result, tokens_in, tokens_out = await _ainvoke_structured(
                llm, provider_name, model_name, messages, output_schema, timeout_secs
            )
            latency = int((time.monotonic() - t0) * 1000)
            cost_eur = estimate_cost_eur(model_name, tokens_in, tokens_out)
            print(
                f"✅ LLM [{provider_name}/{model_name}] {latency}ms "
                f"in={tokens_in} out={tokens_out} ~€{cost_eur} "
                f"{'(fallback)' if is_fallback else ''}"
            )
            return result, LLMCallLog(
                provider=provider_name,
                model=model_name,
                latency_ms=latency,
                status="fallback_used" if is_fallback else "success",
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                cost_eur=cost_eur,
            )
        except asyncio.TimeoutError:
            latency = int((time.monotonic() - t0) * 1000)
            msg = f"{provider_name}: timeout after {timeout_secs}s"
            errors.append(msg)
            attempt_logs.append(
                LLMCallLog(
                    provider=provider_name,
                    model=model_name,
                    latency_ms=latency,
                    status="timeout",
                    error_message=msg,
                )
            )
            print(f"⏱️  LLM [{provider_name}] timed out after {latency}ms")
            continue
        except Exception as exc:
            # One correction retry for parse / validation errors on same provider
            if is_structured_parse_error(exc):
                print(
                    f"⚠️  LLM [{provider_name}] parse error — retry once: "
                    f"{str(exc)[:120]}"
                )
                try:
                    retry_messages = list(messages) + [
                        HumanMessage(
                            content=(
                                "Your previous structured output failed validation: "
                                f"{type(exc).__name__}: {str(exc)[:300]}. "
                                f"Return a valid response matching the {output_schema.__name__} schema exactly. "
                                "Do not prefix tool/function names with 'functions.'. "
                                "Do not invent market sizes, competitors, or financial forecasts."
                            )
                        )
                    ]
                    result, tokens_in, tokens_out = await _ainvoke_structured(
                        llm,
                        provider_name,
                        model_name,
                        retry_messages,
                        output_schema,
                        timeout_secs,
                    )
                    latency = int((time.monotonic() - t0) * 1000)
                    cost_eur = estimate_cost_eur(model_name, tokens_in, tokens_out)
                    print(
                        f"✅ LLM [{provider_name}/{model_name}] retry ok {latency}ms "
                        f"in={tokens_in} out={tokens_out} ~€{cost_eur}"
                    )
                    return result, LLMCallLog(
                        provider=provider_name,
                        model=model_name,
                        latency_ms=latency,
                        status="fallback_used" if is_fallback else "success",
                        tokens_in=tokens_in,
                        tokens_out=tokens_out,
                        cost_eur=cost_eur,
                    )
                except Exception as retry_exc:
                    exc = retry_exc

            latency = int((time.monotonic() - t0) * 1000)
            msg = f"{provider_name}: {type(exc).__name__}: {str(exc)[:160]}"
            errors.append(msg)
            attempt_logs.append(
                LLMCallLog(
                    provider=provider_name,
                    model=model_name,
                    latency_ms=latency,
                    status="provider_error",
                    error_message=str(exc)[:500],
                )
            )
            print(f"❌ LLM [{provider_name}] failed: {str(exc)[:100]}")

    raise LLMAllProvidersFailed(errors, attempt_logs=attempt_logs)


async def call_llm_mock(
    output_schema: Type[T],
    title: str,
    **kwargs,
) -> tuple[T, LLMCallLog]:
    """Explicit mock only — used when LLM_MODE=mock (tests / offline)."""
    schema_name = output_schema.__name__

    if "Intake" in schema_name:
        mock_data = {
            "is_complete": False,
            "clarifying_questions": [
                f"Who is the primary user for '{title[:30]}'?",
                "What success metric would you measure in 90 days?",
            ],
            "missing_aspects": [
                "Target user persona",
                "Measurable success criteria",
            ],
            "readiness_notes": (
                f"[MOCK] '{title[:40]}' needs clearer user and success metrics "
                "before formal evaluation."
            ),
            "recommendation": "needs_clarification",
        }
    elif "Critic" in schema_name:
        mock_data = {
            "overall_risk": "medium",
            "weaknesses": [
                f"[MOCK] Assumptions for '{title[:25]}' may be optimistic",
                "Limited evidence for customer acquisition cost",
                "Competitive response not fully modeled",
            ],
            "contradictions": [
                "Market opportunity looks strong while break-even is relatively long",
            ],
            "missing_info": [
                "Pilot customer letters of intent",
                "Detailed regulatory compliance cost",
            ],
            "confidence_in_pipeline": 6,
            "recommendation": "revise",
        }
    elif "Business" in schema_name:
        mock_data = {
            "estimated_cost_eur": f"[MOCK] €80k–120k initial for '{title[:25]}'",
            "estimated_revenue_yr1": "[MOCK] €150k–220k year-1 revenue",
            "break_even_months": 18,
            "key_assumptions": [
                "Pilot customers convert within 6 months",
                "Average contract value ~€25k",
                "Team of 4 FTE for year 1",
            ],
            "risk_factors": [
                "Longer sales cycle than assumed",
                "Competitor price pressure",
                "Regulatory compliance cost overrun",
            ],
            "viability_score": 7,
            "recommendation": "go",
        }
    elif "SearchQueries" in schema_name:
        mock_data = {
            "queries": [
                f"OCR invoice automation ERP Europe competitors",
                f"accounts payable document capture market",
            ],
        }
    elif "Market" in schema_name:
        mock_data = {
            "market_size": f"[MOCK] ~€500M European market for '{title[:30]}'",
            "top_competitors": [
                {
                    "name": "CompetitorA",
                    "description": "Market leader with 35% share",
                    "threat": "high",
                },
                {
                    "name": "CompetitorB",
                    "description": "Growing startup in this space",
                    "threat": "medium",
                },
            ],
            "opportunity_score": 7,
            "key_insights": [
                "Market growing at 15% CAGR",
                "No dominant player in enterprise segment",
                "GDPR compliance is a key differentiator in EU",
            ],
            "recommendation": "invest",
        }
    else:
        # EvaluationResult (+ criterion scores)
        mock_data = {
            "score": 6,
            "summary": f"[MOCK] Automated evaluation for '{title[:40]}'",
            "strengths": ["Innovative approach", "Market potential"],
            "weaknesses": [
                "Needs further research",
                "Resource requirements unclear",
            ],
            "recommendation": "proceed",
            "feasibility": {
                "score": 6,
                "reason": "[MOCK] Credible pilot path assumed for demo.",
            },
            "innovation": {
                "score": 6,
                "reason": "[MOCK] Moderate novelty vs existing tools.",
            },
            "risk": {
                "score": 5,
                "reason": "[MOCK] GDPR and works-council checks still needed.",
            },
            "strategic_fit": {
                "score": 6,
                "reason": "[MOCK] Adjacent to core operations if channels exist.",
            },
        }

    mock_instance = output_schema.model_validate(mock_data)
    return mock_instance, LLMCallLog(
        provider="mock",
        model="mock-v1",
        latency_ms=0,
        status="success",
    )
