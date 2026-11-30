"""
Reviewer override when approving against a negative agent recommendation
=======================================================================

Priority #1: if the human overrides the agent, the reason must be explicit
and stored on the approval (edit_payload.override=true).
"""

from __future__ import annotations

# Agent recommendations that conflict with an Approve decision
NEGATIVE_RECOMMENDATIONS: dict[str, frozenset[str]] = {
    "intake": frozenset({"needs_clarification"}),
    "evaluation": frozenset({"reject"}),
    "market_analysis": frozenset({"avoid"}),
    "business_case": frozenset({"no_go"}),
    "critic": frozenset({"revise", "kill"}),
}


def agent_recommendation_from_output(stage: str, agent_output: dict | None) -> str | None:
    """Pull the agent recommendation string from a stage_run.agent_output blob."""
    if not agent_output:
        return None
    key_by_stage = {
        "intake": "intake_result",
        "evaluation": "evaluation",
        "market_analysis": "market_analysis",
        "business_case": "business_case",
        "critic": "critique",
    }
    nested = agent_output.get(key_by_stage.get(stage, ""))
    if isinstance(nested, dict):
        reco = nested.get("recommendation")
        return str(reco) if reco is not None else None
    return None


def is_approve_override(stage: str, agent_recommendation: str | None) -> bool:
    """True when Approve would override a negative agent recommendation."""
    if not agent_recommendation:
        return False
    negatives = NEGATIVE_RECOMMENDATIONS.get(stage, frozenset())
    return agent_recommendation.strip().lower() in negatives
