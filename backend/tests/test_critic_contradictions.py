"""Critic contradictions name both sources (agent + field) and must cite real fields."""

import pytest
from pydantic import ValidationError

from app.agents.critic import Contradiction, CriticResult, grounded_contradictions
from app.agents.send_back import compose_send_back_feedback, format_contradiction

OUTPUTS = {
    "owner": "Q: Success?\nA: 200 paying users within 12 months.",
    "evaluation": {"recommendation": "proceed", "feasibility": {"score": 9}},
    "market_analysis": {"recommendation": "monitor", "opportunity_score": 6},
    "business_case": {"recommendation": "hold", "viability_score": 5,
                      "finance": {"revenue_yr1_eur": 21413.0}},
}


def _c(issue, a, b):
    return {"issue": issue, "a": {"agent": a[0], "field": a[1]}, "b": {"agent": b[0], "field": b[1]}}


def test_schema_requires_two_distinct_known_sources():
    Contradiction(**_c("x", ("evaluation", "recommendation"), ("business_case", "recommendation")))
    with pytest.raises(ValidationError):  # same source twice
        Contradiction(**_c("x", ("evaluation", "score"), ("evaluation", "score")))
    with pytest.raises(ValidationError):  # unknown agent
        Contradiction(**_c("x", ("critic", "score"), ("evaluation", "score")))
    with pytest.raises(ValidationError):  # bare strings are no longer accepted
        CriticResult(overall_risk="low", weaknesses=["w"], contradictions=["a vs b"],
                     missing_info=["m"], confidence_in_pipeline=5, recommendation="revise")


def test_grounding_drops_invented_fields():
    real = _c("Evaluation says proceed, business case says hold",
              ("evaluation", "recommendation"), ("business_case", "recommendation"))
    nested = _c("Feasibility 9 vs viability 5",
                ("evaluation", "feasibility.score"), ("business_case", "viability_score"))
    owner = _c("Owner target vs projection", ("owner", "answers"), ("business_case", "viability_score"))
    # QA run: critic claimed '200 users within 6 months' from a field that doesn't exist
    invented = _c("Success metrics claim 200 users within 6 months",
                  ("evaluation", "success_metrics"), ("business_case", "customers_by_month"))
    # real Groq output: leaf name of a nested finance field
    leaf = _c("Revenue vs viability", ("business_case", "revenue_yr1_eur"), ("business_case", "viability_score"))
    kept = grounded_contradictions([real, nested, owner, invented, leaf], OUTPUTS)
    assert kept == [real, nested, owner, leaf]
    assert grounded_contradictions([owner], {**OUTPUTS, "owner": None}) == []


def test_send_back_feedback_shows_sources_and_handles_legacy_strings():
    structured = _c("Proceed vs hold", ("evaluation", "recommendation"), ("business_case", "recommendation"))
    assert format_contradiction(structured) == \
        "Proceed vs hold [evaluation.recommendation vs business_case.recommendation]"
    assert format_contradiction("old plain string") == "old plain string"
    text = compose_send_back_feedback(
        critique={"contradictions": [structured, "old plain string"]},
        reviewer_comment="", target_stage="business_case",
    )
    assert "- Proceed vs hold [evaluation.recommendation vs business_case.recommendation]" in text
    assert "- old plain string" in text
