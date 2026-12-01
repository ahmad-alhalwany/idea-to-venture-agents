"""
Regression: deciding on Intake (approve / edit / send_back) must not erase the
owner's clarification answers. They live in the append-only intake_owner_answers
table, which decides never touch and app_user cannot UPDATE/DELETE.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.db.models import (
    ApprovalDecision, Idea, IdeaStage, IntakeOwnerAnswer, StageRun, StageRunStatus, UserRole,
)
from app.db.pipeline_ops import bind_thread
from app.db.session import MigrationsSessionLocal, RLSContext, get_db_session
from app.routers.runs import DecideRequest, _load_owner_answers, _load_owner_context, decide_on_intake
from tests.test_pipeline_system_writes import _fresh_pools, _user  # noqa: F401

pytestmark = pytest.mark.integration

ANSWERS = "Q: What is the price?\nA: Price is 49 EUR per user per month."


class _StubIntakeGraph:
    """Paused at human approval; resume returns a ready intake result."""

    async def aget_state(self, config):
        return SimpleNamespace(next=("human_approval",))

    async def ainvoke(self, command, config):
        return {"intake_result": {"is_complete": True, "recommendation": "ready",
                                  "clarifying_questions": [], "missing_aspects": []}}


async def _cleanup(*user_ids: uuid.UUID) -> None:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            for uid in user_ids:
                for sql in (
                    "DELETE FROM approvals WHERE idea_id IN (SELECT id FROM ideas WHERE owner_id = :uid)",
                    "DELETE FROM stage_runs WHERE idea_id IN (SELECT id FROM ideas WHERE owner_id = :uid)",
                    "DELETE FROM ideas WHERE owner_id = :uid",
                ):
                    await session.execute(text(sql), {"uid": uid})
    # users stay: immutable audit_logs reference them as actors


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "decision",
    [ApprovalDecision.APPROVED, ApprovalDecision.EDITED, ApprovalDecision.SEND_BACK],
)
async def test_intake_decide_keeps_owner_answers(decision):
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(f"own_{suffix}@answers.test", UserRole.OWNER.value)
    reviewer = await _user(f"rev_{suffix}@answers.test", UserRole.REVIEWER.value)
    owner_ctx = RLSContext(user_id=owner.id, user_role=UserRole.OWNER.value)
    rev_ctx = RLSContext(user_id=reviewer.id, user_role=UserRole.REVIEWER.value)
    try:
        async with get_db_session(owner_ctx) as db:
            idea = Idea(
                owner_id=owner.id,
                title=f"Answers idea {suffix}",
                description="Idea used to check owner answers survive intake decides.",
                current_stage=IdeaStage.INTAKE.value,
            )
            db.add(idea)
            await db.flush()
            run = StageRun(idea_id=idea.id, stage=IdeaStage.INTAKE.value, run_number=1,
                           status=StageRunStatus.RUNNING.value,
                           agent_output={"intake_result": {"recommendation": "ready"}})
            db.add(run)
            await db.flush()
            await bind_thread(db, idea_id=idea.id, thread_id=str(run.id),
                              actor_id=owner.id, actor_role=UserRole.OWNER.value)
            db.add(IntakeOwnerAnswer(idea_id=idea.id, round=1, answers=ANSWERS,
                                     answered_by=owner.id))
            idea_id = idea.id

        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
            intake_graph=_StubIntakeGraph())))
        body = DecideRequest(decision=decision, comment="reviewer note",
                             send_back_to="intake" if decision == ApprovalDecision.SEND_BACK else None)
        await decide_on_intake(idea_id, body, reviewer, request)

        async with get_db_session(rev_ctx) as db:
            answers, price = await _load_owner_context(db, idea_id)
            _, round_n = await _load_owner_answers(db, idea_id)
        assert answers == ANSWERS
        assert price == 49.0
        assert round_n == 1

        # Append-only: app_user cannot rewrite or delete answers
        for sql in ("UPDATE intake_owner_answers SET answers = 'x' WHERE idea_id = :id",
                    "DELETE FROM intake_owner_answers WHERE idea_id = :id"):
            with pytest.raises((DBAPIError, ProgrammingError)):
                async with get_db_session(owner_ctx) as db:
                    await db.execute(text(sql), {"id": idea_id})
    finally:
        await _cleanup(owner.id, reviewer.id)
