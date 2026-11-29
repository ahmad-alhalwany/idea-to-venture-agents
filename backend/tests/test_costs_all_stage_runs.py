"""
Bug: idea had 3 llm_calls (mock + groq×2) but UI showed 2.

Root cause was stale React Query after stream end — backend already stored all
calls on their stage_runs (including status=edited). This test locks the
aggregation contract: every llm_call linked to any stage_run of the idea counts.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text

from app.core.security import hash_password
from app.db.models import Idea, IdeaStage, LlmCall, StageRun, StageRunStatus, User, UserRole
from app.db.session import (
    MigrationsSessionLocal,
    RLSContext,
    engine,
    get_db_session,
    migrations_engine,
)


pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def _fresh_pools():
    await engine.dispose()
    await migrations_engine.dispose()
    yield
    await engine.dispose()
    await migrations_engine.dispose()


@pytest.mark.asyncio
async def test_costs_aggregate_includes_edited_and_running_runs():
    suffix = uuid.uuid4().hex[:8]
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            owner = User(
                email=f"cost_{suffix}@test.local",
                hashed_password=hash_password("x"),
                full_name="Cost Owner",
                role=UserRole.OWNER.value,
            )
            session.add(owner)
            await session.flush()
            idea = Idea(
                owner_id=owner.id,
                title=f"Cost agg {suffix}",
                description="Three intake calls across edited+running stage_runs.",
                current_stage=IdeaStage.INTAKE.value,
            )
            session.add(idea)
            await session.flush()
            idea_id = idea.id
            owner_id = owner.id

            runs = []
            for i, status in enumerate(
                (StageRunStatus.EDITED.value, StageRunStatus.EDITED.value, StageRunStatus.RUNNING.value),
                start=1,
            ):
                sr = StageRun(
                    idea_id=idea_id,
                    stage=IdeaStage.INTAKE.value,
                    run_number=i,
                    status=status,
                    agent_output={"clarification_round": i - 1},
                )
                session.add(sr)
                await session.flush()
                runs.append(sr)

            for i, sr in enumerate(runs):
                session.add(
                    LlmCall(
                        stage_run_id=sr.id,
                        provider="mock" if i == 0 else "groq",
                        model="mock-v1" if i == 0 else "openai/gpt-oss-20b",
                        tokens_in=10 * (i + 1),
                        tokens_out=5 * (i + 1),
                        cost_eur=0.0001 * (i + 1),
                        latency_ms=100 + i,
                        status="success",
                    )
                )

    try:
        ctx = RLSContext(user_id=owner_id, user_role=UserRole.OWNER.value)
        async with get_db_session(ctx) as db:
            stage_runs = (
                await db.execute(select(StageRun).where(StageRun.idea_id == idea_id))
            ).scalars().all()
            run_ids = [sr.id for sr in stage_runs]
            assert len(run_ids) == 3

            calls = (
                await db.execute(
                    select(LlmCall)
                    .where(LlmCall.stage_run_id.in_(run_ids))
                    .order_by(LlmCall.called_at.asc())
                )
            ).scalars().all()

        assert len(calls) == 3
        assert sum(c.tokens_in for c in calls) == 10 + 20 + 30
        providers = {c.provider for c in calls}
        assert providers == {"mock", "groq"}
    finally:
        async with MigrationsSessionLocal() as session:
            async with session.begin():
                await session.execute(
                    text("DELETE FROM llm_calls WHERE stage_run_id IN (SELECT id FROM stage_runs WHERE idea_id = :iid)"),
                    {"iid": idea_id},
                )
                await session.execute(
                    text("DELETE FROM stage_runs WHERE idea_id = :iid"), {"iid": idea_id}
                )
                await session.execute(text("DELETE FROM ideas WHERE id = :iid"), {"iid": idea_id})
                await session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": owner_id})
