"""Business Case maths live in Python — not in the LLM."""

from __future__ import annotations

import pytest

from app.agents.finance import (
    HORIZON_MONTHS,
    CostLine,
    compute_finance,
    validate_price_against_owner,
)
from app.agents.idea_context import build_idea_context, extract_owner_price_eur
from app.llm.prompts import (
    build_business_case_prompt,
    build_critic_prompt,
    build_evaluator_prompt,
    build_intake_prompt,
    build_market_prompt,
    build_market_search_queries_prompt,
)


def test_break_even_with_one_time_and_monthly():
    # one_time 12k; monthly cost 0; 100 then 200 customers @ €50
    # m1: 5k-0=5k < 12k; m2: 15k-0=15k >= 12k → month 2
    result = compute_finance(
        price_per_month=50.0,
        price_source="owner",
        customers_by_month=[100, 200, 200],
        cost_items=[CostLine("pilot", 12000, "assumption", "one_time")],
    )
    assert result.break_even_months == 2
    assert result.break_even_label == "2 months"


def test_no_break_even_when_monthly_costs_exceed_revenue():
    """Horizon 36: if monthly costs > monthly revenue, never breaks even."""
    result = compute_finance(
        price_per_month=49.0,
        price_source="owner",
        customers_by_month=[10] * 12,  # padded to 36 with last=10
        cost_items=[
            CostLine("build", 5000, "assumption", "one_time"),
            CostLine("ops", 1000, "assumption", "monthly"),  # 1000 > 49*10=490
        ],
    )
    assert result.break_even_months is None
    assert result.horizon_months == HORIZON_MONTHS
    assert "not reached within 36 months" in result.break_even_label
    assert result.not_reached_reason is not None
    assert "monthly costs" in result.not_reached_reason
    assert "monthly revenue" in result.not_reached_reason


def test_owner_price_extract_and_conflict():
    answers = "Q: Price?\nA: €49 per month subscription"
    assert extract_owner_price_eur(answers) == 49.0
    assert validate_price_against_owner(
        price_per_month=49.0, owner_stated_price_eur=49.0
    ) is None
    conflict = validate_price_against_owner(
        price_per_month=99.0, owner_stated_price_eur=49.0
    )
    assert conflict is not None
    assert "conflict" in conflict
    assert "99" in conflict and "49" in conflict


def test_build_idea_context_reaches_all_agent_prompt_paths():
    """owner_answers must appear in the shared context used by all five agents."""
    answers = "Q: Price?\nA: We charge €49 per month"
    shared = build_idea_context(
        title="Smart invoice",
        description="OCR for workshops",
        owner_answers=answers,
        owner_stated_price_eur=49.0,
        evaluation={"score": 7, "summary": "ok", "recommendation": "proceed"},
        market_analysis={
            "market_size": "~€400M",
            "opportunity_score": 7,
            "recommendation": "invest",
            "key_insights": ["DACH"],
        },
        business_case={
            "finance": {"break_even_months": None, "revenue_yr1_eur": 6000},
            "price_conflict": None,
        },
        reviewer_feedback="Fix pricing",
    )
    assert "€49" in shared
    assert "Owner answers" in shared
    assert "Evaluation" in shared
    assert "Market Analysis" in shared
    assert "Business Case" in shared
    assert "Fix pricing" in shared

    # Each agent path includes shared / owner answers
    intake = shared + "\n" + build_intake_prompt("t", "d")
    eval_p = shared + "\n" + build_evaluator_prompt("t", "d")
    market = shared + "\n" + build_market_prompt(
        title="t",
        description="d",
        evaluation_summary="s",
        evaluation_score=7,
        strengths=["a"],
        research_block="(none)",
    )
    market_q = shared + "\n" + build_market_search_queries_prompt(
        title="t", description="d"
    )
    bc = build_business_case_prompt(
        shared_context=shared,
        evaluation_summary="s",
        evaluation_score=7,
        market_size="m",
        opportunity_score=7,
        market_recommendation="invest",
        key_insights=["i"],
        owner_stated_price_eur=49.0,
    )
    critic = build_critic_prompt(
        shared_context=shared,
        evaluation={"score": 7},
        market_analysis={"opportunity_score": 7},
        business_case={
            "finance": {"break_even_label": "not reached within 36 months"},
            "price_conflict": "price conflict: model price_per_month=99 != owner-stated €49/mo",
            "price_per_month": 99,
            "cost_items": [],
            "risk_factors": [],
            "recommendation": "go",
            "viability_score": 5,
            "break_even_label": "not reached within 36 months",
        },
    )
    for name, prompt in (
        ("intake", intake),
        ("evaluator", eval_p),
        ("market", market),
        ("market_queries", market_q),
        ("business_case", bc),
        ("critic", critic),
    ):
        assert "€49" in prompt or "49" in prompt, f"{name} missing owner price"
        assert "Owner answers" in prompt or "Owner-stated" in prompt, f"{name} missing owner block"


def test_critic_prompt_uses_python_finance_not_llm_narrative():
    shared = build_idea_context(title="t", description="d")
    prompt = build_critic_prompt(
        shared_context=shared,
        evaluation={},
        market_analysis={},
        business_case={
            "finance": {
                "revenue_yr1_eur": 5880,
                "break_even_label": "not reached within 36 months (monthly costs > monthly revenue)",
            },
            "price_conflict": "price conflict: model…",
            "estimated_cost_eur": "IGNORE_LLM_STRING",
        },
    )
    assert "Python finance" in prompt
    assert "5880" in prompt or "revenue_yr1_eur" in prompt
    assert "monthly costs" in prompt
    assert "price_conflict" in prompt
