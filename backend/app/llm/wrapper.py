"""
LLM Wrapper — Provider Fallback + Structured Output + Logging
==============================================================

هذا الملف هو Priority #4 (Operations):
    - Timeouts: كل provider له وقت أقصى
    - Retries: نجرب provider التالي تلقائياً عند الفشل
    - Provider Fallback: Groq → Gemini → Ollama → Mock
    - Logging: كل استدعاء يُسجَّل في llm_calls table

لماذا نفصله عن الـ agents؟
    الـ agents تعرف "ماذا تطلب" (prompt).
    الـ wrapper يعرف "كيف تطلب" (provider, timeout, fallback).
    هذا الفصل يسهّل:
    - تغيير الـ provider بدون تعديل الـ agent
    - اختبار الـ agent بـ mock LLM
    - مراقبة التكلفة بشكل مركزي
"""

import asyncio
import time
from dataclasses import dataclass, field
from typing import Type, TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from app.core.config import get_settings

settings = get_settings()

T = TypeVar("T", bound=BaseModel)


# ── Call Log ──────────────────────────────────────────────────

@dataclass
class LLMCallLog:
    """
    بيانات كل استدعاء LLM — تُحفظ في llm_calls table.
    نُعيدها من الـ wrapper بدلاً من الكتابة مباشرة في DB
    لأن الـ wrapper لا يملك DB session (stateless).
    """
    provider:      str
    model:         str
    latency_ms:    int
    status:        str             # success | timeout | provider_error | fallback_used
    tokens_in:     int   = 0
    tokens_out:    int   = 0
    cost_eur:      float = 0.0     # 0 للـ local/free tier
    error_message: str | None = None


# ── Provider Configuration ────────────────────────────────────

def _get_providers() -> list[tuple[str, BaseChatModel, str]]:
    """
    يُعيد قائمة الـ providers المتاحة بالترتيب المفضّل.

    لماذا نفحص الـ keys هنا وليس عند الـ startup؟
        الـ keys يمكن أن تُضاف بعد الـ startup (env reload).
        أيضاً: هذا يسهّل الاختبار (نضبط env var في الـ test).

    Groq أول لأنه الأسرع (200ms latency مقارنة بـ 1-2s للبقية).
    """
    providers = []

    # Groq — مجاني وسريع جداً
    if settings.groq_api_key:
        try:
            from langchain_groq import ChatGroq
            providers.append((
                "groq",
                ChatGroq(
                    api_key=settings.groq_api_key,
                    model="llama-3.1-8b-instant",
                    temperature=0,
                    max_retries=0,  # نتولى الـ retry نحن
                ),
                "llama-3.1-8b-instant",
            ))
        except ImportError:
            pass

    # Gemini — مجاني مع quota
    if settings.gemini_api_key:
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
            providers.append((
                "gemini",
                ChatGoogleGenerativeAI(
                    google_api_key=settings.gemini_api_key,
                    model="gemini-1.5-flash",
                    temperature=0,
                ),
                "gemini-1.5-flash",
            ))
        except ImportError:
            pass

    # Ollama — محلي مجاني تماماً
    try:
        from langchain_ollama import ChatOllama
        providers.append((
            "ollama",
            ChatOllama(
                base_url=settings.ollama_base_url,
                model="llama3.2",
                temperature=0,
            ),
            "llama3.2",
        ))
    except ImportError:
        pass

    return providers


# ── Main Wrapper Function ─────────────────────────────────────

async def call_llm_structured(
    system_prompt: str,
    user_prompt: str,
    output_schema: Type[T],
    timeout_secs: int = 30,
) -> tuple[T, LLMCallLog]:
    """
    يستدعي LLM مع:
    - Structured output (Pydantic schema)
    - Provider fallback (Groq → Gemini → Ollama)
    - Timeout per provider
    - Detailed logging

    يُعيد (result, log_data) ولا يكتب في DB مباشرة.
    المُستدعي (agent node) مسؤول عن حفظ log_data.

    مثال الاستخدام:
        result, log = await call_llm_structured(
            system_prompt=EVALUATOR_SYSTEM,
            user_prompt=build_evaluator_prompt(title, description),
            output_schema=EvaluationResult,
        )
    """
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]

    providers = _get_providers()
    errors: list[str] = []

    for i, (provider_name, llm, model_name) in enumerate(providers):
        is_fallback = i > 0
        t0 = time.monotonic()

        try:
            structured_llm = llm.with_structured_output(output_schema)

            result = await asyncio.wait_for(
                structured_llm.ainvoke(messages),
                timeout=timeout_secs,
            )

            latency = int((time.monotonic() - t0) * 1000)
            print(f"✅ LLM [{provider_name}/{model_name}] {latency}ms "
                  f"{'(fallback)' if is_fallback else ''}")

            return result, LLMCallLog(
                provider=provider_name,
                model=model_name,
                latency_ms=latency,
                status="fallback_used" if is_fallback else "success",
            )

        except asyncio.TimeoutError:
            latency = int((time.monotonic() - t0) * 1000)
            msg = f"{provider_name}: timeout after {timeout_secs}s"
            errors.append(msg)
            print(f"⏱️  LLM [{provider_name}] timed out after {latency}ms")

        except Exception as exc:
            latency = int((time.monotonic() - t0) * 1000)
            msg = f"{provider_name}: {type(exc).__name__}: {str(exc)[:100]}"
            errors.append(msg)
            print(f"❌ LLM [{provider_name}] failed: {str(exc)[:80]}")

    # كل الـ providers فشلت
    raise LLMAllProvidersFailed(errors)


# ── Mock Fallback (Dev/Test) ──────────────────────────────────

async def call_llm_mock(
    output_schema: Type[T],
    title: str,
    **kwargs,
) -> tuple[T, LLMCallLog]:
    """
    Mock LLM لبيئة التطوير عندما لا يوجد أي provider متاح.
    يُنشئ نموذج Pydantic بقيم افتراضية — ليس للـ production.

    نكتشف نوع الـ schema من اسمه ونُعيد بيانات مناسبة.
    هذا يسمح لنا باستخدام نفس الـ wrapper مع أي agent.
    """
    schema_name = output_schema.__name__

    # Mock data بحسب نوع الـ schema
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
            "estimated_cost_eur":    f"[MOCK] €80k–120k initial for '{title[:25]}'",
            "estimated_revenue_yr1": "[MOCK] €150k–220k year-1 revenue",
            "break_even_months":     18,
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
            "recommendation":  "go",
        }
    elif "Market" in schema_name:
        # sources تُضاف خارج الـ LLM schema من web_search tool
        mock_data = {
            "market_size":       f"[MOCK] ~€500M European market for '{title[:30]}'",
            "top_competitors":   [
                {"name": "CompetitorA", "description": "Market leader with 35% share", "threat": "high"},
                {"name": "CompetitorB", "description": "Growing startup in this space",  "threat": "medium"},
            ],
            "opportunity_score": 7,
            "key_insights":      [
                "Market growing at 15% CAGR",
                "No dominant player in enterprise segment",
                "GDPR compliance is a key differentiator in EU",
            ],
            "recommendation":    "invest",
        }
    else:
        # Default: Evaluator-style mock
        mock_data = {
            "score":          6,
            "summary":        f"[MOCK] Automated evaluation for '{title[:40]}'",
            "strengths":      ["Innovative approach", "Market potential"],
            "weaknesses":     ["Needs further research", "Resource requirements unclear"],
            "recommendation": "proceed",
        }

    mock_instance = output_schema.model_validate(mock_data)

    return mock_instance, LLMCallLog(
        provider="mock",
        model="mock-v1",
        latency_ms=0,
        status="success",
    )


# ── Custom Exception ──────────────────────────────────────────

class LLMAllProvidersFailed(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__(f"All LLM providers failed: {'; '.join(errors)}")
