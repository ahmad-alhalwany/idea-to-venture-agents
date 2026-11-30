"""
Critic Agent — LLM Quality Evals
=================================

يقيس أن الـ Critic يُخرج مراجعة عدائية صالحة البنية،
ومع real LLM يفرّق بين pipeline قوي وpipeline ضعيف.
"""

import os

import pytest

from app.agents.critic import CriticResult
from app.llm.prompts import CRITIC_SYSTEM, build_critic_prompt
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


def _pipeline_context(idea: EvalIdea) -> tuple[dict, dict, dict]:
    """يبني مخرجات وهمية للوكلاء الثلاثة حسب فئة الفكرة."""
    mid = (idea.min_score + idea.max_score) // 2
    if idea.category == "strong":
        evaluation = {
            "score": mid,
            "summary": f"Strong strategic fit for {idea.title}",
            "strengths": ["Clear ROI", "Integrates with existing systems"],
            "weaknesses": ["Needs change management"],
            "recommendation": "proceed",
        }
        market = {
            "market_size": "~€500M European market",
            "top_competitors": [{"name": "IncumbentA", "description": "Legacy leader", "threat": "medium"}],
            "opportunity_score": 8,
            "key_insights": ["Growing demand", "Underserved mid-market"],
            "recommendation": "invest",
        }
        business = {
            "estimated_cost_eur": "€90,000",
            "estimated_revenue_yr1": "€200,000",
            "break_even_months": 14,
            "break_even_label": "14 months",
            "key_assumptions": ["Pilot customers in 6 months"],
            "risk_factors": ["Sales cycle variance"],
            "viability_score": 8,
            "recommendation": "go",
            "price_per_month": 50,
            "price_source": "assumption",
            "cost_items": [
                {"name": "build", "amount_eur": 40000, "source": "assumption", "cost_type": "one_time"}
            ],
            "finance": {
                "revenue_yr1_eur": 200000,
                "break_even_months": 14,
                "break_even_label": "14 months",
            },
            "price_conflict": None,
        }
    else:
        evaluation = {
            "score": mid,
            "summary": f"Weak or speculative idea: {idea.title}",
            "strengths": ["Novelty"],
            "weaknesses": ["No clear buyer", "Unclear ROI"],
            "recommendation": "reject",
        }
        market = {
            "market_size": "Unclear niche",
            "top_competitors": [{"name": "None clear", "description": "Fragmented", "threat": "low"}],
            "opportunity_score": 3,
            "key_insights": ["No proven demand"],
            "recommendation": "avoid",
        }
        business = {
            "estimated_cost_eur": "€200,000",
            "estimated_revenue_yr1": "€30,000",
            "break_even_months": None,
            "break_even_label": "not reached within 36 months (monthly costs > monthly revenue)",
            "key_assumptions": ["Viral adoption"],
            "risk_factors": ["No budget owner", "Distraction risk"],
            "viability_score": 3,
            "recommendation": "no_go",
            "price_per_month": 20,
            "price_source": "assumption",
            "cost_items": [
                {"name": "ops", "amount_eur": 5000, "source": "assumption", "cost_type": "monthly"}
            ],
            "finance": {
                "revenue_yr1_eur": 30000,
                "break_even_months": None,
                "break_even_label": "not reached within 36 months (monthly costs > monthly revenue)",
            },
            "price_conflict": None,
        }
    return evaluation, market, business


async def run_critic(idea: EvalIdea) -> CriticResult:
    from app.agents.idea_context import build_idea_context

    evaluation, market, business = _pipeline_context(idea)
    shared = build_idea_context(
        title=idea.title,
        description=idea.description,
        evaluation=evaluation,
        market_analysis=market,
        business_case=business,
    )
    user_prompt = build_critic_prompt(
        shared_context=shared,
        evaluation=evaluation,
        market_analysis=market,
        business_case=business,
    )
    try:
        result, _ = await call_llm_structured(
            system_prompt=CRITIC_SYSTEM,
            user_prompt=user_prompt,
            output_schema=CriticResult,
            timeout_secs=45,
        )
        return result
    except LLMAllProvidersFailed:
        result, _ = await call_llm_mock(
            output_schema=CriticResult,
            title=idea.title,
        )
        return result


# ── Schema Tests ──────────────────────────────────────────────

@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_critic_schema_required_fields(idea: EvalIdea):
    result = await run_critic(idea)
    for field in (
        "overall_risk",
        "weaknesses",
        "contradictions",
        "missing_info",
        "confidence_in_pipeline",
        "recommendation",
    ):
        assert hasattr(result, field), f"Missing: {field}"


@pytest.mark.eval
@pytest.mark.parametrize("idea", EVAL_IDEAS, ids=[i.id for i in EVAL_IDEAS])
async def test_critic_schema_enums_and_ranges(idea: EvalIdea):
    result = await run_critic(idea)

    assert result.overall_risk in ("low", "medium", "high")
    assert result.recommendation in ("advance", "revise", "kill")
    assert isinstance(result.confidence_in_pipeline, int)
    assert 1 <= result.confidence_in_pipeline <= 10
    assert len(result.weaknesses) >= 1
    assert len(result.missing_info) >= 1
    assert isinstance(result.contradictions, list)


# ── Quality Tests (real LLM) ──────────────────────────────────

@pytest.mark.eval
@requires_real_llm
@pytest.mark.parametrize(
    "idea",
    [i for i in EVAL_IDEAS if i.category == "strong"],
    ids=[i.id for i in EVAL_IDEAS if i.category == "strong"],
)
async def test_critic_quality_strong_not_kill(idea: EvalIdea):
    result = await run_critic(idea)
    assert result.recommendation != "kill", (
        f"[{idea.id}] Coherent strong pipeline should not be 'kill'"
    )
    assert result.confidence_in_pipeline >= 4


@pytest.mark.eval
@requires_real_llm
@pytest.mark.parametrize(
    "idea",
    [i for i in EVAL_IDEAS if i.category == "weak"],
    ids=[i.id for i in EVAL_IDEAS if i.category == "weak"],
)
async def test_critic_quality_weak_not_blind_advance(idea: EvalIdea):
    result = await run_critic(idea)
    assert result.recommendation != "advance", (
        f"[{idea.id}] Weak/contradictory pipeline should not be 'advance'"
    )
    assert result.confidence_in_pipeline <= 7


@pytest.mark.eval
@requires_real_llm
async def test_critic_quality_relative_confidence():
    strong = EVAL_IDEAS_BY_ID["eval-001"]
    weak   = EVAL_IDEAS_BY_ID["eval-007"]
    strong_r = await run_critic(strong)
    weak_r   = await run_critic(weak)
    assert strong_r.confidence_in_pipeline > weak_r.confidence_in_pipeline, (
        f"Strong confidence ({strong_r.confidence_in_pipeline}) should be "
        f"> weak ({weak_r.confidence_in_pipeline})"
    )
