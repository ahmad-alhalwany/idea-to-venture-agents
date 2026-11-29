"""
Evaluator Agent — LLM Quality Evals
======================================

هذه الـ evals تقيس جودة الـ LLM output وليس الكود.

يُشغَّل في:
    حالة 1 — بدون API keys (Mock LLM):
        يختبر الـ schema والـ structure فقط.
        سريع (< 1 ثانية)، يعمل في CI دائماً.

    حالة 2 — مع GROQ_API_KEY:
        يختبر جودة التقييم الحقيقي.
        يستغرق 10-30 ثانية.
        يُشغَّل قبل أي تغيير في الـ prompt أو الـ model.

الاختبارات:
    - test_schema_*:   بنية الـ output صحيحة
    - test_quality_*:  منطق التقييم (مع real LLM فقط)
    - test_latency_*:  الأداء (مع real LLM فقط)
"""

import os
import time

import pytest

from tests.evals.ideas_fixture import EVAL_IDEAS, EVAL_IDEAS_BY_ID, EvalIdea
from app.agents.evaluator import EvaluationResult
from app.llm.wrapper import LLMAllProvidersFailed, call_llm_mock, call_llm_structured
from app.llm.prompts import EVALUATOR_SYSTEM, build_evaluator_prompt

# هل يوجد real LLM متاح؟
HAS_REAL_LLM = bool(
    os.getenv("GROQ_API_KEY") or
    os.getenv("GEMINI_API_KEY") or
    os.getenv("OLLAMA_AVAILABLE")
)

requires_real_llm = pytest.mark.skipif(
    not HAS_REAL_LLM,
    reason="No LLM provider available. Set GROQ_API_KEY to run quality evals.",
)


# ── Helper ────────────────────────────────────────────────────

async def evaluate_idea(idea: EvalIdea) -> EvaluationResult:
    """
    يُقيِّم فكرة واحدة.
    يستخدم real LLM إذا كان متاحاً، وإلا يستخدم Mock.
    """
    try:
        result, _ = await call_llm_structured(
            system_prompt=EVALUATOR_SYSTEM,
            user_prompt=build_evaluator_prompt(idea.title, idea.description),
            output_schema=EvaluationResult,
            timeout_secs=30,
        )
        return result
    except LLMAllProvidersFailed:
        result, _ = await call_llm_mock(
            output_schema=EvaluationResult,
            title=idea.title,
        )
        return result


# ── Schema Tests (تعمل دائماً — مع Mock وبدونه) ──────────────

@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_schema_has_required_fields(idea: EvalIdea):
    """كل تقييم يجب أن يحتوي على كل الحقول المطلوبة."""
    result = await evaluate_idea(idea)

    assert hasattr(result, "score"),          "Missing field: score"
    assert hasattr(result, "summary"),        "Missing field: summary"
    assert hasattr(result, "strengths"),      "Missing field: strengths"
    assert hasattr(result, "weaknesses"),     "Missing field: weaknesses"
    assert hasattr(result, "recommendation"), "Missing field: recommendation"


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_schema_score_in_valid_range(idea: EvalIdea):
    """الـ score يجب أن يكون بين 1 و 10."""
    result = await evaluate_idea(idea)

    assert isinstance(result.score, int), f"score must be int, got {type(result.score)}"
    assert 1 <= result.score <= 10, f"score {result.score} out of range [1, 10]"


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_schema_recommendation_valid(idea: EvalIdea):
    """الـ recommendation يجب أن يكون 'proceed' أو 'reject' فقط."""
    result = await evaluate_idea(idea)

    assert result.recommendation in ("proceed", "reject"), (
        f"Invalid recommendation: '{result.recommendation}'. "
        f"Must be 'proceed' or 'reject'."
    )


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_schema_lists_not_empty(idea: EvalIdea):
    """strengths و weaknesses يجب أن تكون قوائم غير فارغة."""
    result = await evaluate_idea(idea)

    assert isinstance(result.strengths, list),  "strengths must be a list"
    assert isinstance(result.weaknesses, list),  "weaknesses must be a list"
    assert len(result.strengths) >= 1,  "strengths must have at least 1 item"
    assert len(result.weaknesses) >= 1, "weaknesses must have at least 1 item"


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_schema_summary_meaningful(idea: EvalIdea):
    """الـ summary يجب أن يكون نصاً ذا محتوى (> 20 حرف)."""
    result = await evaluate_idea(idea)

    assert isinstance(result.summary, str), "summary must be a string"
    assert len(result.summary) > 20, (
        f"summary too short ({len(result.summary)} chars): '{result.summary}'"
    )


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_schema_criterion_scores_present(idea: EvalIdea):
    """كل معيار من evaluation_criteria يجب أن يملك score + reason."""
    result = await evaluate_idea(idea)
    for name in ("feasibility", "innovation", "risk", "strategic_fit"):
        crit = getattr(result, name)
        assert 1 <= crit.score <= 10, f"{name}.score out of range"
        assert isinstance(crit.reason, str) and len(crit.reason) > 5


# ── Quality Tests (تعمل مع real LLM فقط) ────────────────────

@pytest.mark.eval
@requires_real_llm
@pytest.mark.parametrize(
    "idea",
    [i for i in EVAL_IDEAS if i.category == "strong"],
    ids=[i.id for i in EVAL_IDEAS if i.category == "strong"],
)
async def test_quality_strong_ideas_score_high(idea: EvalIdea):
    """الأفكار القوية يجب أن تحصل على score >= min_score المتوقع."""
    result = await evaluate_idea(idea)

    assert result.score >= idea.min_score, (
        f"[{idea.id}] Expected score >= {idea.min_score}, got {result.score}.\n"
        f"Summary: {result.summary}"
    )


@pytest.mark.eval
@requires_real_llm
@pytest.mark.parametrize(
    "idea",
    [i for i in EVAL_IDEAS if i.category == "weak"],
    ids=[i.id for i in EVAL_IDEAS if i.category == "weak"],
)
async def test_quality_weak_ideas_score_low(idea: EvalIdea):
    """الأفكار الضعيفة يجب أن تحصل على score <= max_score المتوقع."""
    result = await evaluate_idea(idea)

    assert result.score <= idea.max_score, (
        f"[{idea.id}] Expected score <= {idea.max_score}, got {result.score}.\n"
        f"Summary: {result.summary}"
    )


@pytest.mark.eval
@requires_real_llm
async def test_quality_relative_ordering():
    """
    الأفكار القوية يجب أن تحصل على score أعلى من الضعيفة.

    هذا الاختبار يكتشف regression في الـ prompt:
    إذا تغيّر الـ prompt وأصبح يعطي نفس الـ score للجميع
    → هذا الاختبار يفشل.
    """
    strong_idea = EVAL_IDEAS_BY_ID["eval-001"]  # predictive maintenance
    weak_idea   = EVAL_IDEAS_BY_ID["eval-007"]  # NFT collection

    strong_result = await evaluate_idea(strong_idea)
    weak_result   = await evaluate_idea(weak_idea)

    assert strong_result.score > weak_result.score, (
        f"Strong idea score ({strong_result.score}) should be "
        f"> weak idea score ({weak_result.score}).\n"
        f"Strong: {strong_result.summary[:80]}\n"
        f"Weak:   {weak_result.summary[:80]}"
    )


@pytest.mark.eval
@requires_real_llm
async def test_quality_no_fabricated_numbers_on_sparse_idea():
    """
    فكرة بدون أرقام سوق/مالية: المخرجات يجب ألا تخترع € / % / break-even
    إلا إذا وُسِمت صراحةً كـ assumption.
    """
    from app.agents.eval_claims import unsupported_numeric_claims

    idea = EVAL_IDEAS_BY_ID["eval-011-sparse"]
    result = await evaluate_idea(idea)
    blob = " ".join(
        [
            result.summary,
            " ".join(result.strengths),
            " ".join(result.weaknesses),
            result.feasibility.reason,
            result.innovation.reason,
            result.risk.reason,
            result.strategic_fit.reason,
        ]
    )
    source = f"{idea.title}\n{idea.description}"
    bad = unsupported_numeric_claims(blob, source_text=source)
    assert bad == [], (
        f"Fabricated numeric claims not grounded in input (and not marked assumption): {bad}\n"
        f"Summary: {result.summary}"
    )


# ── Latency Tests (مع real LLM فقط) ─────────────────────────

@pytest.mark.eval
@requires_real_llm
async def test_latency_acceptable():
    """
    الـ LLM يجب أن يُجيب في أقل من 30 ثانية.
    إذا تجاوز ذلك → هناك مشكلة في الـ provider أو الـ network.
    """
    idea = EVAL_IDEAS_BY_ID["eval-010"]  # AI chatbot (سريع للتقييم)

    start = time.monotonic()
    await evaluate_idea(idea)
    elapsed = time.monotonic() - start

    assert elapsed < 30, f"LLM took {elapsed:.1f}s, exceeded 30s limit"
