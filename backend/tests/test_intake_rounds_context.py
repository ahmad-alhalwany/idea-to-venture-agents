"""
Demo finding: after the 2nd clarification round, Intake re-asked round-1 questions
(invoice volume, formats, accuracy, DATEV) that the owner had already answered.
Both rounds did reach the prompt; llama3.2 copied the 'Q:' lines back as new
questions. Guard: every round reaches Intake and later stages, and an answered
question is never asked again.
"""

from __future__ import annotations

import uuid

import pytest

from app.agents import intake as intake_mod
from app.agents.clarifications import drop_answered_questions
from app.agents.idea_context import build_idea_context
from app.agents.intake import IntakeResult, check_intake_node
from app.db.models import Idea, IdeaStage, IntakeOwnerAnswer, UserRole
from app.db.session import MigrationsSessionLocal
from app.llm.wrapper import LLMCallLog
from app.routers.runs import _load_owner_answers
from tests.test_intake_owner_answers_persist import _cleanup
from tests.test_pipeline_system_writes import _fresh_pools, _user  # noqa: F401

ROUND_1 = (
    "Q: What is the average monthly volume of supplier invoices for a typical small workshop?\n"
    "A: About 80-150 supplier invoices per month.\n\n"
    "Q: How will the app integrate with DATEV and lexoffice?\n"
    "A: lexoffice REST API; DATEV-compatible CSV export in the pilot."
)
ROUND_2 = (
    "Q: What specific success metrics will you track?\n"
    "A: Invoice entry time -50%, extraction accuracy above 95%.\n\n"
    "Q: How will the app handle invoices with non-standard layouts or missing fields, "
    "and what is the fallback process for manual review?\n"
    "A: Low-confidence fields go to a manual review queue."
)


def test_answered_questions_are_dropped_even_with_case_and_punctuation_changes():
    answers = ROUND_1 + "\n\n--- round ---\n\n" + ROUND_2
    questions = [
        "What is the average monthly volume of supplier invoices for a typical small workshop?",
        "how will the app integrate with DATEV and lexoffice",  # same question, reformatted
        # real llama3.2 output: round-2 question cut short
        "How will the app handle invoices with non-standard layouts or missing fields?",
        "What is the planned onboarding process for new workshops?",  # genuinely new
        "What is the price?",  # short: never matched by containment alone
    ]
    assert drop_answered_questions(questions, answers) == [
        "What is the planned onboarding process for new workshops?",
        "What is the price?",
    ]
    assert drop_answered_questions(questions, None) == questions


@pytest.mark.asyncio
async def test_round_one_with_only_repeated_questions_goes_to_reviewer(monkeypatch):
    async def fake_llm(**_):
        return IntakeResult(
            is_complete=False, recommendation="needs_clarification", readiness_notes="gaps",
            clarifying_questions=["How will the app integrate with DATEV and lexoffice?"],
        ), LLMCallLog(provider="mock", model="mock", latency_ms=0, status="success")

    monkeypatch.setattr(intake_mod, "call_llm_structured", fake_llm)
    out = await check_intake_node({
        "idea_id": str(uuid.uuid4()), "owner_id": str(uuid.uuid4()), "stage_run_id": str(uuid.uuid4()),
        "title": "Invoices", "description": "Invoice extraction app for workshops.",
        "owner_answers": ROUND_1, "clarification_round": 1,
    })
    result = out["intake_result"]
    assert result["clarifying_questions"] == []
    assert result["still_incomplete"] is True  # owner has nothing to answer → reviewer gate


@pytest.mark.integration
@pytest.mark.asyncio
async def test_round_two_prompt_has_both_rounds_and_does_not_reask(monkeypatch):
    owner = await _user(f"own_{uuid.uuid4().hex[:8]}@rounds.test", UserRole.OWNER.value)
    try:
        async with MigrationsSessionLocal() as s:
            async with s.begin():
                idea = Idea(owner_id=owner.id, title="Smart invoice processing for small workshops",
                            description="OCR + LLM app that extracts supplier invoice data for workshops.",
                            current_stage=IdeaStage.INTAKE.value)
                s.add(idea)
                await s.flush()
                for n, text in ((1, ROUND_1), (2, ROUND_2)):
                    s.add(IntakeOwnerAnswer(idea_id=idea.id, round=n, answers=text, answered_by=owner.id))
                idea_id = idea.id
        async with MigrationsSessionLocal() as s:
            answers, round_n = await _load_owner_answers(s, idea_id)
        assert round_n == 2

        seen = {}

        async def fake_llm(*, system_prompt, user_prompt, output_schema, **_):
            seen["prompt"] = user_prompt
            # what llama3.2 returned in the demo: round-1 questions verbatim + one new one
            return IntakeResult(
                is_complete=False, recommendation="needs_clarification", readiness_notes="gaps",
                missing_aspects=["volume"],
                clarifying_questions=[
                    "What is the average monthly volume of supplier invoices for a typical small workshop?",
                    "How will the app integrate with DATEV and lexoffice?",
                    "Who signs the pilot agreement on the workshop side?",
                ],
            ), LLMCallLog(provider="mock", model="mock", latency_ms=0, status="success")

        monkeypatch.setattr(intake_mod, "call_llm_structured", fake_llm)
        out = await check_intake_node({
            "idea_id": str(idea_id), "owner_id": str(owner.id), "stage_run_id": str(uuid.uuid4()),
            "title": "Smart invoice processing for small workshops",
            "description": "OCR + LLM app that extracts supplier invoice data for workshops.",
            "owner_answers": answers, "clarification_round": round_n,
        })

        for fact in ("80-150 supplier invoices", "DATEV-compatible CSV", "accuracy above 95%"):
            assert fact in seen["prompt"], fact  # both rounds reached the round-2 prompt
        assert out["intake_result"]["clarifying_questions"] == [
            "Who signs the pilot agreement on the workshop side?"
        ]
        # later stages (Evaluation, Market, ...) get every round too
        later = build_idea_context(title="t", description="d", owner_answers=answers)
        assert "80-150 supplier invoices" in later and "accuracy above 95%" in later
    finally:
        await _cleanup(owner.id)
