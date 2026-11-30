"""
Send-back marks later StageRuns as stale so pipeline UI hides old outputs
until those stages are re-run.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text

from app.core.security import hash_password
from app.db.models import Idea, IdeaStage, StageRun, StageRunStatus, User, UserRole
from app.db.session import MigrationsSessionLocal, engine, migrations_engine
from app.routers.runs import _mark_downstream_stale


pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def _fresh_pools():
    await engine.dispose()
    await migrations_engine.dispose()
    yield
    await engine.dispose()
    await migrations_engine.dispose()


async def _cleanup(*user_ids: uuid.UUID) -> None:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            for uid in user_ids:
                await session.execute(
                    text(
                        "DELETE FROM stage_runs WHERE idea_id IN "
                        "(SELECT id FROM ideas WHERE owner_id = :uid)"
                    ),
                    {"uid": uid},
                )
                await session.execute(
                    text("DELETE FROM ideas WHERE owner_id = :uid"), {"uid": uid}
                )
                await session.execute(
                    text("DELETE FROM users WHERE id = :uid"), {"uid": uid}
                )


@pytest.mark.asyncio
async def test_send_back_to_business_case_marks_critic_stale():
    suffix = uuid.uuid4().hex[:8]
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            owner = User(
                email=f"own_{suffix}@stale.test",
                hashed_password=hash_password("x"),
                full_name="Owner",
                role=UserRole.OWNER.value,
            )
            session.add(owner)
            await session.flush()
            idea = Idea(
                title="Stale test",
                description="x",
                owner_id=owner.id,
                current_stage=IdeaStage.BUSINESS_CASE.value,
            )
            session.add(idea)
            await session.flush()
            critic_run = StageRun(
                idea_id=idea.id,
                stage=IdeaStage.CRITIC.value,
                status=StageRunStatus.APPROVED.value,
                run_number=1,
                agent_output={"critique": {"recommendation": "revise"}},
            )
            bc_run = StageRun(
                idea_id=idea.id,
                stage=IdeaStage.BUSINESS_CASE.value,
                status=StageRunStatus.APPROVED.value,
                run_number=1,
                agent_output={"business_case": {"recommendation": "go"}},
            )
            session.add_all([critic_run, bc_run])
            await session.flush()
            owner_id = owner.id
            idea_id = idea.id
            critic_id = critic_run.id
            bc_id = bc_run.id

    try:
        async with MigrationsSessionLocal() as session:
            async with session.begin():
                marked = await _mark_downstream_stale(
                    session,
                    idea_id=idea_id,
                    target_stage="business_case",
                )
                assert marked == ["critic"]

                critic = (
                    await session.execute(
                        select(StageRun).where(StageRun.id == critic_id)
                    )
                ).scalar_one()
                bc = (
                    await session.execute(
                        select(StageRun).where(StageRun.id == bc_id)
                    )
                ).scalar_one()
                assert critic.status == StageRunStatus.STALE.value
                # target stage itself is not marked stale
                assert bc.status == StageRunStatus.APPROVED.value
    finally:
        await _cleanup(owner_id)


@pytest.mark.asyncio
async def test_send_back_to_evaluation_marks_all_downstream():
    suffix = uuid.uuid4().hex[:8]
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            owner = User(
                email=f"own2_{suffix}@stale.test",
                hashed_password=hash_password("x"),
                full_name="Owner",
                role=UserRole.OWNER.value,
            )
            session.add(owner)
            await session.flush()
            idea = Idea(
                title="Stale multi",
                description="x",
                owner_id=owner.id,
                current_stage=IdeaStage.EVALUATION.value,
            )
            session.add(idea)
            await session.flush()
            runs = []
            for i, stage in enumerate(
                (
                    IdeaStage.MARKET_ANALYSIS.value,
                    IdeaStage.BUSINESS_CASE.value,
                    IdeaStage.CRITIC.value,
                ),
                start=1,
            ):
                runs.append(
                    StageRun(
                        idea_id=idea.id,
                        stage=stage,
                        status=StageRunStatus.APPROVED.value,
                        run_number=1,
                        agent_output={stage: {"ok": True}},
                    )
                )
            session.add_all(runs)
            await session.flush()
            owner_id = owner.id
            idea_id = idea.id
            run_ids = [r.id for r in runs]

    try:
        async with MigrationsSessionLocal() as session:
            async with session.begin():
                marked = await _mark_downstream_stale(
                    session,
                    idea_id=idea_id,
                    target_stage="evaluation",
                )
                assert set(marked) == {
                    "market_analysis",
                    "business_case",
                    "critic",
                }
                for rid in run_ids:
                    sr = (
                        await session.execute(
                            select(StageRun).where(StageRun.id == rid)
                        )
                    ).scalar_one()
                    assert sr.status == StageRunStatus.STALE.value
    finally:
        await _cleanup(owner_id)
