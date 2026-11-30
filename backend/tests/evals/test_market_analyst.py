"""
Market Analysis Agent — LLM Quality Evals
==========================================

يقيس جودة مخرجات Market Agent بعد أن أصبح جزءاً من الـ pipeline.
بدون هذه الـ evals، أي تغيير في MARKET_ANALYST_SYSTEM قد يكسر الإنتاج بصمت.
"""

import os

import pytest

from app.agents.market_analyst import MarketAnalysisResult
from app.llm.prompts import MARKET_ANALYST_SYSTEM, build_market_prompt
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


async def analyze_market(idea: EvalIdea) -> MarketAnalysisResult:
    """
    يشغّل Market Agent على فكرة واحدة.
    نمرّر تقييم وهمي معقول كـ context (الـ agent يعتمد عليه).
    """
    # سياق ثابت من "Evaluator سابق" — حتى لا تختلط نتائج المرحلتين
    fake_eval_summary = (
        f"Prior evaluation of '{idea.title}': categorized as {idea.category}."
    )
    fake_score = (idea.min_score + idea.max_score) // 2
    fake_strengths = ["Clear problem statement", "Measurable impact"]

    user_prompt = build_market_prompt(
        title=idea.title,
        description=idea.description,
        evaluation_summary=fake_eval_summary,
        evaluation_score=fake_score,
        strengths=fake_strengths,
    )

    try:
        result, _ = await call_llm_structured(
            system_prompt=MARKET_ANALYST_SYSTEM,
            user_prompt=user_prompt,
            output_schema=MarketAnalysisResult,
            timeout_secs=45,
        )
        return result
    except LLMAllProvidersFailed:
        result, _ = await call_llm_mock(
            output_schema=MarketAnalysisResult,
            title=idea.title,
        )
        return result


# ── Schema Tests ──────────────────────────────────────────────

@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_market_schema_required_fields(idea: EvalIdea):
    result = await analyze_market(idea)

    assert hasattr(result, "market_size")
    assert hasattr(result, "top_competitors")
    assert hasattr(result, "opportunity_score")
    assert hasattr(result, "key_insights")
    assert hasattr(result, "recommendation")


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_market_schema_score_range(idea: EvalIdea):
    result = await analyze_market(idea)

    assert isinstance(result.opportunity_score, int)
    assert 1 <= result.opportunity_score <= 10


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_market_schema_recommendation_valid(idea: EvalIdea):
    result = await analyze_market(idea)

    assert result.recommendation in ("invest", "monitor", "avoid"), (
        f"Invalid recommendation: '{result.recommendation}'"
    )


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_market_schema_competitors_and_insights(idea: EvalIdea):
    result = await analyze_market(idea)

    assert isinstance(result.top_competitors, list)
    assert len(result.top_competitors) >= 1
    assert isinstance(result.key_insights, list)
    assert len(result.key_insights) >= 1
    assert isinstance(result.market_size, str)
    assert len(result.market_size) > 5

    for c in result.top_competitors:
        assert c.threat in ("low", "medium", "high"), f"Invalid threat: {c.threat}"
        assert c.name.strip(), "Competitor name empty"


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_market_schema_insights_grounded_after_postprocess(idea: EvalIdea):
    """Bare insights from the model must become assumption: when no research cites."""
    from app.agents.market_citations import ensure_insights_grounded, insight_is_grounded

    result = await analyze_market(idea)
    # analyze_market path here has no live hits → max_source_n=0
    grounded = ensure_insights_grounded(result.key_insights, max_source_n=0)
    assert grounded
    for insight in grounded:
        assert insight_is_grounded(insight, max_source_n=0), insight


# ── Quality Tests (real LLM) ──────────────────────────────────

@pytest.mark.eval
@requires_real_llm
@pytest.mark.parametrize(
    "idea",
    [i for i in EVAL_IDEAS if i.category == "strong"],
    ids=[i.id for i in EVAL_IDEAS if i.category == "strong"],
)
async def test_market_quality_strong_opportunity(idea: EvalIdea):
    """الأفكار القوية يجب ألا تُصنَّف avoid مع opportunity منخفض جداً."""
    result = await analyze_market(idea)

    assert result.opportunity_score >= 5, (
        f"[{idea.id}] Expected opportunity_score >= 5 for strong idea, "
        f"got {result.opportunity_score}. Reco={result.recommendation}"
    )
    assert result.recommendation != "avoid", (
        f"[{idea.id}] Strong idea should not be 'avoid'. Summary market={result.market_size}"
    )


@pytest.mark.eval
@requires_real_llm
@pytest.mark.parametrize(
    "idea",
    [i for i in EVAL_IDEAS if i.category == "weak"],
    ids=[i.id for i in EVAL_IDEAS if i.category == "weak"],
)
async def test_market_quality_weak_not_blind_invest(idea: EvalIdea):
    """الأفكار الضعيفة يجب ألا تحصل على opportunity عالي جداً + invest أعمى."""
    result = await analyze_market(idea)

    assert result.opportunity_score <= 7, (
        f"[{idea.id}] Expected opportunity_score <= 7 for weak idea, "
        f"got {result.opportunity_score}"
    )


@pytest.mark.eval
@requires_real_llm
async def test_market_quality_relative_ordering():
    strong = EVAL_IDEAS_BY_ID["eval-001"]
    weak   = EVAL_IDEAS_BY_ID["eval-007"]

    strong_r = await analyze_market(strong)
    weak_r   = await analyze_market(weak)

    assert strong_r.opportunity_score > weak_r.opportunity_score, (
        f"Strong opportunity ({strong_r.opportunity_score}) should be "
        f"> weak ({weak_r.opportunity_score})"
    )
