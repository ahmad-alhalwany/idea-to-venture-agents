"""Business Case maths live in Python — not in the LLM."""

from __future__ import annotations

import pytest

from app.agents.finance import CostLine, compute_finance
from app.llm.prompts import build_business_case_prompt


def test_break_even_matches_cumulative_revenue():
    """
    Critic scenario: €49/mo × growing customers vs ~€40k costs.
    Low early revenue cannot break even in 18 months if Y1 revenue is only ~€6k.
    """
    # 12 months × ~10 customers × €49 ≈ €5.9k — never covers €40k
    customers = [10] * 12
    result = compute_finance(
        price_per_month=49.0,
        price_source="owner",
        customers_by_month=customers,
        cost_items=[
            CostLine("build", 35000, "assumption"),
            CostLine("ops", 5000, "assumption"),
        ],
    )
    assert result.revenue_yr1_eur == pytest.approx(49.0 * 10 * 12)
    assert result.total_cost_eur == 40000
    assert result.break_even_months is None
    assert "€40,000" in result.estimated_cost_eur or "€40000" in result.estimated_cost_eur.replace(",", "")


def test_break_even_month_when_cumulative_covers_cost():
    # Month1: 100*50=5k, Month2: 200*50=10k → cum 15k covers 12k at month 2
    result = compute_finance(
        price_per_month=50.0,
        price_source="owner",
        customers_by_month=[100, 200, 200],
        cost_items=[CostLine("pilot", 12000, "assumption")],
    )
    assert result.break_even_months == 2
    assert result.revenue_yr1_eur == 50 * (100 + 200 + 200)


def test_owner_price_appears_in_business_case_prompt():
    prompt = build_business_case_prompt(
        title="Smart invoice",
        description="OCR for workshops",
        evaluation_summary="Solid",
        evaluation_score=7,
        market_size="~€400M",
        opportunity_score=7,
        market_recommendation="invest",
        key_insights=["DACH niche"],
        owner_answers="Q: What price?\nA: €49 per month subscription",
    )
    assert "€49" in prompt
    assert "Owner answers" in prompt or "owner" in prompt.lower()
    assert "price_per_month" in prompt
    assert "must match" in prompt.lower() or "source=owner" in prompt.lower()
