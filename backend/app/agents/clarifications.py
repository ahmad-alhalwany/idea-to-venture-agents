"""
Owner clarification rounds for Intake
=======================================

Priority #1 (Human approval): owner answers gaps; reviewer still decides.
Priority #2 (Permissions): only the idea owner submits answers.

Rules:
- owner_answers is separate from reviewer_feedback
- Max 2 answer rounds; then escalate to reviewer with "still incomplete"
- audit_logs store IDs / counts only (no answer text)
"""

from __future__ import annotations

import re

MAX_CLARIFICATION_ROUNDS = 2
STILL_INCOMPLETE_NOTE = "still incomplete"
AUDIT_EVENT_OWNER_ANSWERS = "intake_owner_answers"


def format_owner_answers(questions: list[str], answers: list[str]) -> str:
    """Pair clarifying questions with owner answers for the LLM prompt."""
    lines: list[str] = []
    for i, answer in enumerate(answers):
        q = questions[i] if i < len(questions) else f"Question {i + 1}"
        a = (answer or "").strip()
        if not a:
            continue
        lines.append(f"Q: {q.strip()}\nA: {a}")
    return "\n\n".join(lines)


def _norm_question(q: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", q.lower()).strip()


def drop_answered_questions(questions: list[str], owner_answers: str | None) -> list[str]:
    """Remove questions the owner already answered (the 'Q:' lines of any round).
    Small models (llama3.2) copied those lines back as new questions, sometimes cut short.
    shortcut: catches verbatim, re-cased/punctuated or truncated copies, not paraphrases."""
    asked = {
        _norm_question(line[2:])
        for line in (owner_answers or "").splitlines()
        if line.startswith("Q:")
    }

    def answered(q: str) -> bool:
        n = _norm_question(q)
        return n in asked or (len(n) >= 30 and any(n in a or a in n for a in asked))

    return [q for q in questions if not answered(q)]


def merge_owner_answers(previous: str | None, new_block: str) -> str:
    """Accumulate answers across clarification rounds."""
    prev = (previous or "").strip()
    new = (new_block or "").strip()
    if not prev:
        return new
    if not new:
        return prev
    return f"{prev}\n\n--- round ---\n\n{new}"


def should_escalate(recommendation: str, clarification_round: int) -> bool:
    """After max owner answer rounds, still incomplete → reviewer gate."""
    return (
        recommendation == "needs_clarification"
        and clarification_round >= MAX_CLARIFICATION_ROUNDS
    )


def apply_still_incomplete(intake_result: dict) -> dict:
    """Annotate intake_result for reviewer with an explicit still-incomplete note."""
    out = dict(intake_result)
    out["still_incomplete"] = True
    notes = (out.get("readiness_notes") or "").strip()
    if STILL_INCOMPLETE_NOTE.lower() not in notes.lower():
        out["readiness_notes"] = (
            f"{notes} {STILL_INCOMPLETE_NOTE}.".strip()
            if notes
            else f"Idea is {STILL_INCOMPLETE_NOTE}."
        )
    return out


def can_owner_answer(
    recommendation: str,
    clarification_round: int,
    still_incomplete: bool = False,
) -> bool:
    return (
        recommendation == "needs_clarification"
        and not still_incomplete
        and clarification_round < MAX_CLARIFICATION_ROUNDS
    )
