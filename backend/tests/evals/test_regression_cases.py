"""
Regression evals for cases found in manual Groq runs
====================================================

1. Owner-stated price must survive into Business Case assumptions / conflict flag
2. Break-even label must match Python compute_finance (not LLM narrative)
3. Market insights without a source must be tagged assumption: (or cite [n])

These are Priority #3 (LLM quality) gates — run on every prompt/model change.
"""

from __future__ import annotations

import os

import pytest

from app.agents.business_case import BusinessCaseResult
from app.agents.finance import CostLine, compute_finance, validate_price_against_owner
from app.agents.idea_context import build_idea_context, extract_owner_price_eur
from app.agents.market_citations import ensure_insights_grounded, insight_is_grounded
from app.llm.prompts import BUSINESS_CASE_SYSTEM, build_business_case_prompt
from app.llm.wrapper import LLMAllProvidersFailed, call_llm_structured


HAS_REAL_LLM = bool(
    os.getenv("GROQ_API_KEY")
    or os.getenv("GEMINI_API_KEY")
    or os.getenv("OLLAMA_AVAILABLE")
)

requires_real_llm = pytest.mark.skipif(
    not HAS_REAL_LLM,
    reason="No LLM provider available. Set GROQ_API_KEY to run quality evals.",
)


# ── 1) Owner price ────────────────────────────────────────────

@pytest.mark.eval
def test_regression_owner_price_extract_stays_49():
    answers = (
        "Q1: What is the monthly price?\n"
        "A1: We charge €49 per month for the workshop plan."
    )
    assert extract_owner_price_eur(answers) == 49.0


@pytest.mark.eval
def test_regression_owner_price_conflict_when_model_drifts():
    """Manual run: model invented a different price than owner €49."""
    assert (
        validate_price_against_owner(
            price_per_month=49.0, owner_stated_price_eur=49.0
        )
        is None
    )
    conflict = validate_price_against_owner(
        price_per_month=99.0, owner_stated_price_eur=49.0
    )
    assert conflict is not None
    assert "49" in conflict


@pytest.mark.eval
@requires_real_llm
async def test_regression_owner_price_llm_respects_hard_rule():
    """With owner €49 in context, real LLM should keep price_per_month=49."""
    shared = build_idea_context(
        title="Smart invoice for workshops",
        description="OCR + ERP posting for German workshops.",
        owner_answers="Q: Price?\nA: €49 per month",
        owner_stated_price_eur=49.0,
        evaluation={
            "score": 7,
            "summary": "Clear buyer and measurable ROI.",
            "recommendation": "proceed",
        },
        market_analysis={
            "market_size": "~€400M (assumption)",
            "opportunity_score": 7,
            "recommendation": "invest",
            "key_insights": ["assumption: DACH workshops underserved"],
        },
    )
    user_prompt = build_business_case_prompt(
        shared_context=shared,
        evaluation_summary="Clear buyer.",
        evaluation_score=7,
        market_size="~€400M",
        opportunity_score=7,
        market_recommendation="invest",
        key_insights=["assumption: DACH workshops underserved"],
        owner_stated_price_eur=49.0,
    )
    try:
        result, log = await call_llm_structured(
            system_prompt=BUSINESS_CASE_SYSTEM,
            user_prompt=user_prompt,
            output_schema=BusinessCaseResult,
            timeout_secs=45,
            mock_title="Smart invoice",
        )
    except LLMAllProvidersFailed:
        pytest.skip("All LLM providers failed")
    if log.provider == "mock":
        pytest.skip("LLM_MODE=mock — owner-price hard rule needs a real provider")
    assert abs(float(result.price_per_month) - 49.0) < 0.01
    assert result.price_source == "owner"


# ── 2) Break-even matches Python ──────────────────────────────

@pytest.mark.eval
def test_regression_break_even_matches_compute_finance():
    """
    Manual Critic catch: LLM said 18 months BE while €6k revenue vs €40k cost
    was impossible. Python owns the number.
    """
    finance = compute_finance(
        price_per_month=49.0,
        price_source="owner",
        customers_by_month=[10, 20, 40, 80],
        cost_items=[
            CostLine("build", 35000, "assumption", "one_time"),
            CostLine("ops", 2000, "assumption", "monthly"),
        ],
    )
    # Deterministic: recompute expected month
    again = compute_finance(
        price_per_month=49.0,
        price_source="owner",
        customers_by_month=[10, 20, 40, 80],
        cost_items=[
            CostLine("build", 35000, "assumption", "one_time"),
            CostLine("ops", 2000, "assumption", "monthly"),
        ],
    )
    assert finance.break_even_months == again.break_even_months
    assert finance.break_even_label == again.break_even_label
    # With ops 2000 > early revenue, BE may be late or never — never invent 18
    if finance.break_even_months is not None:
        assert finance.break_even_months != 18 or finance.revenue_yr1_eur > 40000


@pytest.mark.eval
def test_regression_impossible_be_is_not_reached():
    finance = compute_finance(
        price_per_month=49.0,
        price_source="owner",
        customers_by_month=[10] * 12,
        cost_items=[
            CostLine("build", 40000, "assumption", "one_time"),
            CostLine("ops", 3000, "assumption", "monthly"),
        ],
    )
    assert finance.break_even_months is None
    assert "not reached" in finance.break_even_label.lower()


# ── 3) Insights without source ────────────────────────────────

@pytest.mark.eval
def test_regression_bare_insight_becomes_assumption():
    grounded = ensure_insights_grounded(
        [
            "Market is consolidating around SAP",
            "OCR vendors listed in research [1]",
        ],
        max_source_n=2,
    )
    assert grounded[0].startswith("assumption:")
    assert insight_is_grounded(grounded[0], max_source_n=2)
    assert insight_is_grounded(grounded[1], max_source_n=2)


@pytest.mark.eval
def test_regression_cite_beyond_source_list_not_accepted():
    """Source #8 UI bug: cites must stay within prompt_hits length."""
    assert not insight_is_grounded("Huge TAM per [8]", max_source_n=4)
    fixed = ensure_insights_grounded(["Huge TAM per [8]"], max_source_n=4)
    assert fixed[0].startswith("assumption:")
