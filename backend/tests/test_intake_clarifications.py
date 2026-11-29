"""
Owner clarification rounds — unit tests (no LLM / no DB).

Covers:
- owner_answers formatting (separate from reviewer_feedback)
- max 2 rounds → still incomplete escalation
- prompt wiring uses owner_answers section
"""

from app.agents.clarifications import (
    MAX_CLARIFICATION_ROUNDS,
    STILL_INCOMPLETE_NOTE,
    apply_still_incomplete,
    can_owner_answer,
    format_owner_answers,
    max_clarification_round,
    merge_owner_answers,
    should_escalate,
)
from app.llm.prompts import build_intake_prompt


def test_max_rounds_is_two():
    assert MAX_CLARIFICATION_ROUNDS == 2


def test_format_owner_answers_pairs_questions():
    text = format_owner_answers(
        ["Who is the user?", "What is success?"],
        ["Plant supervisors", "20% less downtime"],
    )
    assert "Q: Who is the user?" in text
    assert "A: Plant supervisors" in text
    assert "Q: What is success?" in text
    assert "A: 20% less downtime" in text


def test_format_skips_blank_answers():
    text = format_owner_answers(["Q1", "Q2"], ["only first", "  "])
    assert "only first" in text
    assert "Q2" not in text


def test_merge_accumulates_rounds():
    merged = merge_owner_answers("round1", "round2")
    assert "round1" in merged
    assert "round2" in merged
    assert "--- round ---" in merged


def test_escalate_only_after_two_rounds_and_still_needs_clarification():
    assert should_escalate("needs_clarification", 0) is False
    assert should_escalate("needs_clarification", 1) is False
    assert should_escalate("needs_clarification", 2) is True
    assert should_escalate("ready", 2) is False


def test_apply_still_incomplete_annotates_notes():
    out = apply_still_incomplete(
        {
            "is_complete": False,
            "clarifying_questions": ["More detail?"],
            "missing_aspects": ["metrics"],
            "readiness_notes": "Gaps remain.",
            "recommendation": "needs_clarification",
            "still_incomplete": False,
        }
    )
    assert out["still_incomplete"] is True
    assert STILL_INCOMPLETE_NOTE in out["readiness_notes"].lower()


def test_can_owner_answer_respects_cap_and_escalation():
    assert can_owner_answer("needs_clarification", 0) is True
    assert can_owner_answer("needs_clarification", 1) is True
    assert can_owner_answer("needs_clarification", 2) is False
    assert can_owner_answer("ready", 0) is False
    assert can_owner_answer("needs_clarification", 0, still_incomplete=True) is False


def test_build_intake_prompt_owner_answers_separate_from_reviewer():
    prompt = build_intake_prompt(
        "Title",
        "Description text",
        reviewer_feedback="Reviewer says add ROI",
        owner_answers="Q: Who?\nA: Ops team",
    )
    assert "Owner answers to clarifying questions:" in prompt
    assert "Q: Who?\nA: Ops team" in prompt
    assert "Additional notes from the reviewer:" in prompt
    assert "Reviewer says add ROI" in prompt
    # لا نخلط مسار الـ owner مع reviewer_feedback القديم
    assert "submitter/reviewer" not in prompt


def test_max_clarification_round_ignores_empty_latest_run():
    """Bug: latest StageRun with empty agent_output must not reset counter to 0."""
    assert max_clarification_round(
        [
            {"clarification_round": 1, "owner_answers": "..."},
            {},  # brand-new run before persist
            None,
        ]
    ) == 1
    assert max_clarification_round([]) == 0
    assert max_clarification_round([{"clarification_round": 2}]) == 2
