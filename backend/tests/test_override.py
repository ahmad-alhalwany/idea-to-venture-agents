"""Override reason: Approve against a negative agent recommendation."""

import pytest
from fastapi import HTTPException

from app.agents.override import (
    NEGATIVE_RECOMMENDATIONS,
    agent_recommendation_from_output,
    is_approve_override,
)
from app.db.models import ApprovalDecision
from app.routers.runs import _require_override_comment


def test_critic_revise_and_kill_are_negative():
    assert "revise" in NEGATIVE_RECOMMENDATIONS["critic"]
    assert "kill" in NEGATIVE_RECOMMENDATIONS["critic"]


def test_is_approve_override_critic():
    assert is_approve_override("critic", "revise")
    assert is_approve_override("critic", "KILL")
    assert not is_approve_override("critic", "advance")
    assert not is_approve_override("critic", None)


def test_agent_recommendation_from_nested_output():
    out = {"critique": {"recommendation": "revise", "overall_risk": "high"}}
    assert agent_recommendation_from_output("critic", out) == "revise"
    assert agent_recommendation_from_output("critic", {}) is None


def test_require_override_comment_blocks_empty_approve():
    with pytest.raises(HTTPException) as exc:
        _require_override_comment(
            stage="critic",
            decision=ApprovalDecision.APPROVED,
            comment="",
            agent_output={"critique": {"recommendation": "revise"}},
        )
    assert exc.value.status_code == 400
    assert "Override reason required" in str(exc.value.detail)


def test_require_override_comment_returns_payload():
    payload = _require_override_comment(
        stage="critic",
        decision=ApprovalDecision.APPROVED,
        comment="Board accepts residual risk for pilot.",
        agent_output={"critique": {"recommendation": "kill"}},
    )
    assert payload == {
        "override": True,
        "agent_recommendation": "kill",
        "reason": "Board accepts residual risk for pilot.",
    }


def test_require_override_comment_skips_when_advance():
    assert (
        _require_override_comment(
            stage="critic",
            decision=ApprovalDecision.APPROVED,
            comment="",
            agent_output={"critique": {"recommendation": "advance"}},
        )
        is None
    )


def test_require_override_comment_skips_non_approve():
    assert (
        _require_override_comment(
            stage="critic",
            decision=ApprovalDecision.REJECTED,
            comment="",
            agent_output={"critique": {"recommendation": "revise"}},
        )
        is None
    )
