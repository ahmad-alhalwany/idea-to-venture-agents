"""
Intake Agent — LLM Quality Evals
=================================

يقيس أن Intake يكتشف الفجوات ويطلب توضيحات عند الحاجة،
ولا يمرّر أفكاراً فارغة للتقييم.
"""

import os

import pytest

from app.agents.intake import IntakeResult
from app.llm.prompts import INTAKE_SYSTEM, build_intake_prompt
from app.llm.wrapper import LLMAllProvidersFailed, call_llm_mock, call_llm_structured
from tests.evals.ideas_fixture import EVAL_IDEAS, EVAL_IDEAS_BY_ID, EvalIdea

HAS_REAL_LLM = bool(
    os.getenv("GROQ_API_KEY")
    or os.getenv("GEMINI_API_KEY")
    or os.getenv("OLLAMA_AVAILABLE")
)

requires_real_llm = pytest.mark.skipif(
    not HAS_REAL_LLM,
    reason="No LLM provider available. Set GROQ_API_KEY to run quality evals.",
)


# أفكار إضافية لفحص الـ intake specifically
VAGUE_IDEA = EvalIdea(
    id="intake-vague",
    title="Something with AI",
    description="We should use AI somehow to improve things in the company somehow.",
    category="weak",
    min_score=1,
    max_score=3,
)


async def run_intake(
    idea: EvalIdea,
    feedback: str | None = None,
    owner_answers: str | None = None,
) -> IntakeResult:
    user_prompt = build_intake_prompt(
        idea.title,
        idea.description,
        reviewer_feedback=feedback,
        owner_answers=owner_answers,
    )
    try:
        result, _ = await call_llm_structured(
            system_prompt=INTAKE_SYSTEM,
            user_prompt=user_prompt,
            output_schema=IntakeResult,
            timeout_secs=30,
        )
        return result
    except LLMAllProvidersFailed:
        result, _ = await call_llm_mock(
            output_schema=IntakeResult,
            title=idea.title,
        )
        return result


# ── Schema Tests ──────────────────────────────────────────────

@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_intake_schema_required_fields(idea: EvalIdea):
    result = await run_intake(idea)
    for field in (
        "is_complete",
        "clarifying_questions",
        "missing_aspects",
        "readiness_notes",
        "recommendation",
    ):
        assert hasattr(result, field), f"Missing: {field}"


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_intake_schema_recommendation_valid(idea: EvalIdea):
    result = await run_intake(idea)
    assert result.recommendation in ("ready", "needs_clarification")
    assert isinstance(result.is_complete, bool)
    assert isinstance(result.clarifying_questions, list)
    assert isinstance(result.missing_aspects, list)
    assert isinstance(result.readiness_notes, str)
    assert len(result.readiness_notes) > 10


@pytest.mark.eval
async def test_intake_schema_with_feedback():
    """إعادة intake مع reviewer notes يجب أن تبقى schema-valid."""
    result = await run_intake(
        VAGUE_IDEA,
        feedback="Primary users are factory supervisors. Success metric: 20% downtime reduction in 90 days.",
    )
    assert result.recommendation in ("ready", "needs_clarification")


@pytest.mark.eval
async def test_intake_schema_with_owner_answers():
    """إعادة intake مع owner_answers (منفصل عن reviewer_feedback) تبقى schema-valid."""
    result = await run_intake(
        VAGUE_IDEA,
        owner_answers=(
            "Q: Who is the primary user?\n"
            "A: Factory supervisors on the night shift.\n\n"
            "Q: What success metric?\n"
            "A: 20% downtime reduction in 90 days."
        ),
    )
    assert result.recommendation in ("ready", "needs_clarification")


# ── Quality Tests (real LLM) ──────────────────────────────────

@pytest.mark.eval
@requires_real_llm
async def test_intake_quality_vague_needs_clarification():
    result = await run_intake(VAGUE_IDEA)
    assert result.recommendation == "needs_clarification", (
        f"Vague idea should need clarification, got {result.recommendation}"
    )
    assert len(result.clarifying_questions) >= 1
    assert result.is_complete is False


@pytest.mark.eval
@requires_real_llm
@pytest.mark.parametrize(
    "idea",
    [i for i in EVAL_IDEAS if i.category == "strong"],
    ids=[i.id for i in EVAL_IDEAS if i.category == "strong"],
)
async def test_intake_quality_strong_often_ready(idea: EvalIdea):
    """الأفكار القوية المفصّلة يجب ألا تُرفض كـ incomplete دائماً."""
    result = await run_intake(idea)
    # نسمح بـ needs_clarification لكن نتوقع أسئلة أقل من الفكرة الغامضة
    vague = await run_intake(VAGUE_IDEA)
    assert len(result.clarifying_questions) <= len(vague.clarifying_questions) + 2


@pytest.mark.eval
@requires_real_llm
async def test_intake_quality_feedback_improves_readiness():
    before = await run_intake(VAGUE_IDEA)
    after = await run_intake(
        VAGUE_IDEA,
        feedback=(
            "Primary users: plant maintenance engineers. "
            "Value: predict equipment failure 72h ahead. "
            "Success metric: 25% fewer unplanned outages in pilot of 3 lines."
        ),
    )
    # بعد التوضيحات: إما ready، أو على الأقل ليس أسوأ بشكل صارخ
    if before.recommendation == "needs_clarification":
        assert after.recommendation in ("ready", "needs_clarification")
        if after.recommendation == "needs_clarification":
            assert len(after.clarifying_questions) <= len(before.clarifying_questions)
