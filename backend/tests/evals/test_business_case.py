"""
Business Case Agent — LLM Quality Evals
=========================================

LLM returns assumptions only; Python compute_finance owns totals.
"""

import os

import pytest

from app.agents.business_case import BusinessCaseResult
from app.agents.finance import CostLine, compute_finance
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
            mock_title=idea.title,
        )
        return result
    except LLMAllProvidersFailed:
        result, _ = await call_llm_mock(
            output_schema=BusinessCaseResult,
            title=idea.title,
        )
        return result


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_bc_schema_assumption_fields(idea: EvalIdea):
    result = await build_case(idea)

    for field in (
        "price_per_month",
        "price_source",
        "customers_by_month",
        "cost_items",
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
    assert result.price_per_month > 0
    assert result.price_source in ("owner", "market", "assumption")
    assert len(result.customers_by_month) >= 1
    assert len(result.cost_items) >= 1


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_bc_computed_finance_matches_assumptions(idea: EvalIdea):
    """Python totals must equal the arithmetic of LLM assumptions."""
    result = await build_case(idea)
    finance = compute_finance(
        price_per_month=result.price_per_month,
        price_source=result.price_source,
        customers_by_month=result.customers_by_month,
        cost_items=[
            CostLine(c.name, c.amount_eur, c.source) for c in result.cost_items
        ],
    )
    expected_rev = result.price_per_month * sum(result.customers_by_month)
    assert finance.revenue_yr1_eur == pytest.approx(expected_rev)
    assert finance.total_cost_eur == pytest.approx(
        sum(c.amount_eur for c in result.cost_items)
    )


@pytest.mark.eval
@requires_real_llm
@pytest.mark.parametrize(
    "idea",
    [i for i in EVAL_IDEAS if i.category == "strong"],
    ids=[i.id for i in EVAL_IDEAS if i.category == "strong"],
)
async def test_bc_quality_strong_not_nogo(idea: EvalIdea):
    result = await build_case(idea)
    assert result.viability_score >= 5
    assert result.recommendation != "no_go"


@pytest.mark.eval
@requires_real_llm
@pytest.mark.parametrize(
    "idea",
    [i for i in EVAL_IDEAS if i.category == "weak"],
    ids=[i.id for i in EVAL_IDEAS if i.category == "weak"],
)
async def test_bc_quality_weak_not_blind_go(idea: EvalIdea):
    result = await build_case(idea)
    assert result.viability_score <= 7


@pytest.mark.eval
@requires_real_llm
async def test_bc_quality_relative_ordering():
    strong = EVAL_IDEAS_BY_ID["eval-001"]
    weak = EVAL_IDEAS_BY_ID["eval-007"]
    strong_r = await build_case(strong)
    weak_r = await build_case(weak)
    assert strong_r.viability_score > weak_r.viability_score
