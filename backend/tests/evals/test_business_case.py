"""
Business Case Agent — LLM Quality Evals
=========================================

يقيس جودة التقدير المالي الأولي.
الـ Business Case يعتمد على evaluation + market_analysis → نمرّر context ثابت.
"""

import os

import pytest

from app.agents.business_case import BusinessCaseResult
from app.llm.prompts import BUSINESS_CASE_SYSTEM, build_business_case_prompt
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


async def build_case(idea: EvalIdea) -> BusinessCaseResult:
    mid_score = (idea.min_score + idea.max_score) // 2
    # سياق Market ثابت يعتمد على فئة الفكرة
    if idea.category == "strong":
        market_size, opp, reco = "~€800M addressable market", 8, "invest"
        insights = ["Growing demand", "Clear buyer", "Differentiation possible"]
    elif idea.category == "weak":
        market_size, opp, reco = "Unclear / niche hobby market", 3, "avoid"
        insights = ["No clear buyer", "Weak ROI story", "High distraction risk"]
    else:
        market_size, opp, reco = "~€120M niche market", 6, "monitor"
        insights = ["Moderate demand", "Some competition", "Needs pilot"]

    user_prompt = build_business_case_prompt(
        title=idea.title,
        description=idea.description,
        evaluation_summary=f"Prior eval: {idea.category} idea.",
        evaluation_score=mid_score,
        market_size=market_size,
        opportunity_score=opp,
        market_recommendation=reco,
        key_insights=insights,
    )

    try:
        result, _ = await call_llm_structured(
            system_prompt=BUSINESS_CASE_SYSTEM,
            user_prompt=user_prompt,
            output_schema=BusinessCaseResult,
            timeout_secs=45,
        )
        return result
    except LLMAllProvidersFailed:
        result, _ = await call_llm_mock(
            output_schema=BusinessCaseResult,
            title=idea.title,
        )
        return result


# ── Schema Tests ──────────────────────────────────────────────

@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_bc_schema_required_fields(idea: EvalIdea):
    result = await build_case(idea)

    for field in (
        "estimated_cost_eur",
        "estimated_revenue_yr1",
        "break_even_months",
        "key_assumptions",
        "risk_factors",
        "viability_score",
        "recommendation",
    ):
        assert hasattr(result, field), f"Missing field: {field}"


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_bc_schema_score_and_recommendation(idea: EvalIdea):
    result = await build_case(idea)

    assert isinstance(result.viability_score, int)
    assert 1 <= result.viability_score <= 10
    assert result.recommendation in ("go", "hold", "no_go")
    assert isinstance(result.break_even_months, int)
    assert 1 <= result.break_even_months <= 120


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_bc_schema_lists_and_money_strings(idea: EvalIdea):
    result = await build_case(idea)

    assert len(result.key_assumptions) >= 1
    assert len(result.risk_factors) >= 1
    assert len(result.estimated_cost_eur) > 3
    assert len(result.estimated_revenue_yr1) > 3


# ── Quality Tests (real LLM) ──────────────────────────────────

@pytest.mark.eval
@requires_real_llm
@pytest.mark.parametrize(
    "idea",
    [i for i in EVAL_IDEAS if i.category == "strong"],
    ids=[i.id for i in EVAL_IDEAS if i.category == "strong"],
)
async def test_bc_quality_strong_not_nogo(idea: EvalIdea):
    result = await build_case(idea)

    assert result.viability_score >= 5, (
        f"[{idea.id}] Expected viability_score >= 5, got {result.viability_score}"
    )
    assert result.recommendation != "no_go", (
        f"[{idea.id}] Strong idea with invest-market context should not be no_go"
    )


@pytest.mark.eval
@requires_real_llm
@pytest.mark.parametrize(
    "idea",
    [i for i in EVAL_IDEAS if i.category == "weak"],
    ids=[i.id for i in EVAL_IDEAS if i.category == "weak"],
)
async def test_bc_quality_weak_not_blind_go(idea: EvalIdea):
    result = await build_case(idea)

    assert result.viability_score <= 7, (
        f"[{idea.id}] Expected viability_score <= 7 for weak idea, "
        f"got {result.viability_score}"
    )


@pytest.mark.eval
@requires_real_llm
async def test_bc_quality_relative_ordering():
    strong = EVAL_IDEAS_BY_ID["eval-001"]
    weak   = EVAL_IDEAS_BY_ID["eval-007"]

    strong_r = await build_case(strong)
    weak_r   = await build_case(weak)

    assert strong_r.viability_score > weak_r.viability_score, (
        f"Strong viability ({strong_r.viability_score}) should be "
        f"> weak ({weak_r.viability_score})"
    )
