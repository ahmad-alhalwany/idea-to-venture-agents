"""
Pipeline system writes (SECURITY DEFINER) — Priority #1 Human approval + #2 Permissions.

Owner must start Intake (bind thread) without raw UPDATE on ideas.
Reviewer advances stage. Owner cannot rewrite current_stage directly.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.core.security import hash_password
from app.db.models import Idea, IdeaStage, StageRun, StageRunStatus, User, UserRole
from app.db.pipeline_ops import advance_stage, bind_thread, set_embedding
from app.db.session import (
    MigrationsSessionLocal,
    RLSContext,
    engine,
    get_db_session,
    migrations_engine,
)
from app.rag.embeddings import MOCK_MODEL, format_vector_literal, mock_embed


pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def _fresh_pools():
    await engine.dispose()
    await migrations_engine.dispose()
    yield
    await engine.dispose()
    await migrations_engine.dispose()


async def _user(email: str, role: str) -> User:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            u = User(
                email=email,
                hashed_password=hash_password("x"),
                full_name=email,
                role=role,
            )
            session.add(u)
            await session.flush()
            session.expunge(u)
            return u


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
async def test_owner_intake_bind_reviewer_advance_owner_cannot_raw_update():
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(f"own_{suffix}@pipe.test", UserRole.OWNER.value)
    reviewer = await _user(f"rev_{suffix}@pipe.test", UserRole.REVIEWER.value)
    try:
        owner_ctx = RLSContext(user_id=owner.id, user_role=UserRole.OWNER.value)
        rev_ctx = RLSContext(user_id=reviewer.id, user_role=UserRole.REVIEWER.value)

        # 1) Owner creates idea + embedding via SECURITY DEFINER
        async with get_db_session(owner_ctx) as db:
            idea = Idea(
                owner_id=owner.id,
                title=f"Pipe idea {suffix}",
                description="Owner-created idea for pipeline system-write e2e test.",
                current_stage=IdeaStage.INTAKE.value,
            )
            db.add(idea)
            await db.flush()
            idea_id = idea.id
            lit = format_vector_literal(mock_embed(idea.title + idea.description))
            await set_embedding(
                db,
                idea_id=idea_id,
                embedding_literal=lit,
                model=MOCK_MODEL,
                actor_id=owner.id,
                actor_role=UserRole.OWNER.value,
            )

        # 2) Owner starts Intake: insert stage_run + bind_thread (must succeed)
        thread_id = str(uuid.uuid4())
        async with get_db_session(owner_ctx) as db:
            sr = StageRun(
                idea_id=idea_id,
                stage=IdeaStage.INTAKE.value,
                run_number=1,
                status=StageRunStatus.RUNNING.value,
            )
            db.add(sr)
            await db.flush()
            await bind_thread(
                db,
                idea_id=idea_id,
                thread_id=thread_id,
                actor_id=owner.id,
                actor_role=UserRole.OWNER.value,
            )

        async with MigrationsSessionLocal() as session:
            row = (
                await session.execute(
                    select(Idea.langgraph_thread_id, Idea.current_stage).where(
                        Idea.id == idea_id
                    )
                )
            ).one()
            assert row.langgraph_thread_id == thread_id
            assert row.current_stage == IdeaStage.INTAKE.value

        # 3) Owner raw UPDATE current_stage must fail (REVOKE + no policy)
        async with get_db_session(owner_ctx) as db:
            with pytest.raises((DBAPIError, ProgrammingError)):
                await db.execute(
                    text(
                        "UPDATE ideas SET current_stage = 'venture_ready' "
                        "WHERE id = CAST(:id AS uuid)"
                    ),
                    {"id": str(idea_id)},
                )
                await db.flush()

        # Owner must not call advance_stage either
        async with get_db_session(owner_ctx) as db:
            with pytest.raises(DBAPIError):
                await advance_stage(
                    db,
                    idea_id=idea_id,
                    from_stage=IdeaStage.INTAKE.value,
                    to_stage=IdeaStage.EVALUATION.value,
                    actor_id=owner.id,
                    actor_role=UserRole.OWNER.value,
                )

        # 4) Reviewer advances intake → evaluation
        async with get_db_session(rev_ctx) as db:
            await advance_stage(
                db,
                idea_id=idea_id,
                from_stage=IdeaStage.INTAKE.value,
                to_stage=IdeaStage.EVALUATION.value,
                actor_id=reviewer.id,
                actor_role=UserRole.REVIEWER.value,
            )

        async with MigrationsSessionLocal() as session:
            stage = (
                await session.execute(
                    select(Idea.current_stage).where(Idea.id == idea_id)
                )
            ).scalar_one()
            assert stage == IdeaStage.EVALUATION.value
    finally:
        await _cleanup(owner.id, reviewer.id)
