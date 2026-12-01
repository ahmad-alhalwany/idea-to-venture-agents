"""
Regression: a 400 from decide validation (empty Edit comment / missing override
reason) must not leave the stage run stuck in 'deciding'.

The decide endpoints validate inside the same session as
_claim_stage_run_for_decision, so the HTTPException rolls the claim back.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.db.models import ApprovalDecision, Idea, IdeaStage, StageRun, StageRunStatus, UserRole
from app.db.session import MigrationsSessionLocal, RLSContext, get_db_session
from app.routers.runs import _claim_stage_run_for_decision, _require_override_comment
from tests.test_pipeline_system_writes import _cleanup, _fresh_pools, _user  # noqa: F401

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_override_400_inside_claim_session_keeps_run_decidable():
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(f"own_{suffix}@stuck.test", UserRole.OWNER.value)
    reviewer = await _user(f"rev_{suffix}@stuck.test", UserRole.REVIEWER.value)
    try:
        owner_ctx = RLSContext(user_id=owner.id, user_role=UserRole.OWNER.value)
        rev_ctx = RLSContext(user_id=reviewer.id, user_role=UserRole.REVIEWER.value)

        async with get_db_session(owner_ctx) as db:
            idea = Idea(
                owner_id=owner.id,
                title=f"Stuck idea {suffix}",
                description="Idea used to check that a 400 does not strand the run.",
                current_stage=IdeaStage.INTAKE.value,
            )
            db.add(idea)
            await db.flush()
            sr = StageRun(
                idea_id=idea.id,
                stage=IdeaStage.INTAKE.value,
                run_number=1,
                status=StageRunStatus.RUNNING.value,
                agent_output={"critique": {"recommendation": "revise"}},
            )
            db.add(sr)
            await db.flush()
            idea_id, sr_id = idea.id, sr.id

        # Same shape as decide_on_*: claim, then validate in the same session
        with pytest.raises(HTTPException) as exc:
            async with get_db_session(rev_ctx) as db:
                run = await _claim_stage_run_for_decision(
                    db, idea_id=idea_id, stage=IdeaStage.INTAKE.value, stage_run_id=sr_id
                )
                _require_override_comment(
                    stage="critic",
                    decision=ApprovalDecision.APPROVED,
                    comment="",
                    agent_output=dict(run.agent_output or {}),
                )
        assert exc.value.status_code == 400

        async with MigrationsSessionLocal() as session:
            status = (
                await session.execute(select(StageRun.status).where(StageRun.id == sr_id))
            ).scalar_one()
        assert status == StageRunStatus.RUNNING.value

        # And the run can still be claimed by a valid decision
        async with get_db_session(rev_ctx) as db:
            run = await _claim_stage_run_for_decision(
                db, idea_id=idea_id, stage=IdeaStage.INTAKE.value, stage_run_id=sr_id
            )
            assert run.status == StageRunStatus.DECIDING.value
    finally:
        await _cleanup(owner.id, reviewer.id)
