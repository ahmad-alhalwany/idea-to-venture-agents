"""Critic send-back: target validation + feedback composition + stale stages."""

from app.agents.send_back import (
    SEND_BACK_TARGETS,
    compose_send_back_feedback,
    is_valid_send_back_target,
    stages_after,
)
from app.db.models import ApprovalDecision, StageRunStatus


def test_send_back_targets_are_earlier_than_critic():
    assert "business_case" in SEND_BACK_TARGETS
    assert "critic" not in SEND_BACK_TARGETS
    assert "venture_ready" not in SEND_BACK_TARGETS
    assert "rejected" not in SEND_BACK_TARGETS


def test_invalid_targets_rejected():
    assert is_valid_send_back_target("business_case")
    assert not is_valid_send_back_target("critic")
    assert not is_valid_send_back_target(None)
    assert not is_valid_send_back_target("")


def test_stages_after_business_case_marks_critic():
    assert stages_after("business_case") == ["critic"]


def test_stages_after_evaluation_includes_downstream():
    assert stages_after("evaluation") == [
        "market_analysis",
        "business_case",
        "critic",
    ]


def test_stages_after_unknown_empty():
    assert stages_after("venture_ready") == []
    assert stages_after("not_a_stage") == []


def test_compose_feedback_includes_critic_and_reviewer():
    text = compose_send_back_feedback(
        critique={
            "recommendation": "revise",
            "overall_risk": "high",
            "weaknesses": ["Break-even arithmetic impossible"],
            "contradictions": ["Revenue €6k vs cost €40k"],
            "missing_info": ["Pilot LOI"],
        },
        reviewer_comment="Please fix the business case numbers using owner €49 price.",
        target_stage="business_case",
    )
    assert "business_case" in text
    assert "revise" in text
    assert "Break-even arithmetic impossible" in text
    assert "Revenue €6k" in text
    assert "€49" in text
    assert "Reviewer notes" in text


def test_approval_decision_enum_has_send_back():
    assert ApprovalDecision.SEND_BACK.value == "send_back"


def test_stage_run_status_has_stale():
    assert StageRunStatus.STALE.value == "stale"
    assert StageRunStatus.SENT_BACK.value == "sent_back"
