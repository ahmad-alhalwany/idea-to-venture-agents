"""
Permission / RLS integration tests (Priority #2).

Runtime path = app_user + get_db_session (set_config only, no SET ROLE).
Seed/cleanup = migrator (BYPASSRLS) عبر MigrationsSessionLocal.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.deps import assert_not_idea_owner
from app.core.security import hash_password
from app.db.models import (
    Approval,
    Idea,
    IdeaStage,
    StageRun,
    StageRunStatus,
    User,
    UserRole,
)
from app.db.session import (
    MigrationsSessionLocal,
    RLSContext,
    engine,
    get_db_session,
    migrations_engine,
)
from fastapi import HTTPException


pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def _fresh_engine_pool():
    """Windows + pytest-asyncio: dispose pool so connections are not bound to a dead loop."""
    await engine.dispose()
    await migrations_engine.dispose()
    yield
    await engine.dispose()
    await migrations_engine.dispose()


async def _seed_user(*, email: str, role: str, full_name: str) -> User:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            user = User(
                email=email,
                hashed_password=hash_password("test-pass-123"),
                full_name=full_name,
                role=role,
            )
            session.add(user)
            await session.flush()
            await session.refresh(user)
            session.expunge(user)
            return user


async def _seed_idea(*, owner_id: uuid.UUID, title: str) -> Idea:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            idea = Idea(
                owner_id=owner_id,
                title=title,
                description=f"Description for {title}",
                current_stage=IdeaStage.EVALUATION.value,
            )
            session.add(idea)
            await session.flush()
            await session.refresh(idea)
            session.expunge(idea)
            return idea


async def _delete_user_tree(user_id: uuid.UUID) -> None:
    """Cleanup seed data as migrator (BYPASSRLS)."""
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            await session.execute(
                text("DELETE FROM approvals WHERE idea_id IN (SELECT id FROM ideas WHERE owner_id = :uid)"),
                {"uid": user_id},
            )
            await session.execute(
                text("DELETE FROM stage_runs WHERE idea_id IN (SELECT id FROM ideas WHERE owner_id = :uid)"),
                {"uid": user_id},
            )
            await session.execute(
                text("DELETE FROM ideas WHERE owner_id = :uid"),
                {"uid": user_id},
            )
            await session.execute(
                text("DELETE FROM users WHERE id = :uid"),
                {"uid": user_id},
            )


@pytest.fixture
async def perm_fixture():
    suffix = uuid.uuid4().hex[:8]
    owner_a = await _seed_user(
        email=f"owner_a_{suffix}@perm.test",
        role=UserRole.OWNER.value,
        full_name="Owner A",
    )
    owner_b = await _seed_user(
        email=f"owner_b_{suffix}@perm.test",
        role=UserRole.OWNER.value,
        full_name="Owner B",
    )
    reviewer = await _seed_user(
        email=f"reviewer_{suffix}@perm.test",
        role=UserRole.REVIEWER.value,
        full_name="Reviewer R",
    )
    idea_a = await _seed_idea(owner_id=owner_a.id, title=f"Idea A {suffix}")
    idea_b = await _seed_idea(owner_id=owner_b.id, title=f"Idea B {suffix}")

    data = {
        "owner_a": owner_a,
        "owner_b": owner_b,
        "reviewer": reviewer,
        "idea_a": idea_a,
        "idea_b": idea_b,
    }
    try:
        yield data
    finally:
        for u in (owner_a, owner_b, reviewer):
            await _delete_user_tree(u.id)


@pytest.mark.asyncio
async def test_owner_cannot_see_other_owners_idea(perm_fixture):
    owner_a = perm_fixture["owner_a"]
    idea_b = perm_fixture["idea_b"]

    ctx = RLSContext(user_id=owner_a.id, user_role=owner_a.role)
    async with get_db_session(ctx) as db:
        visible = (
            await db.execute(select(Idea).where(Idea.id == idea_b.id))
        ).scalar_one_or_none()
        assert visible is None, "Owner A must not see Owner B's idea (RLS)"


@pytest.mark.asyncio
async def test_owner_sees_own_idea(perm_fixture):
    owner_a = perm_fixture["owner_a"]
    idea_a = perm_fixture["idea_a"]

    ctx = RLSContext(user_id=owner_a.id, user_role=owner_a.role)
    async with get_db_session(ctx) as db:
        visible = (
            await db.execute(select(Idea).where(Idea.id == idea_a.id))
        ).scalar_one()
        assert visible.id == idea_a.id


@pytest.mark.asyncio
async def test_reviewer_sees_all_ideas(perm_fixture):
    reviewer = perm_fixture["reviewer"]
    idea_a = perm_fixture["idea_a"]
    idea_b = perm_fixture["idea_b"]

    ctx = RLSContext(user_id=reviewer.id, user_role=reviewer.role)
    async with get_db_session(ctx) as db:
        ids = {
            row.id
            for row in (
                await db.execute(
                    select(Idea).where(Idea.id.in_([idea_a.id, idea_b.id]))
                )
            ).scalars().all()
        }
        assert idea_a.id in ids
        assert idea_b.id in ids


async def _seed_stage_run(idea_id: uuid.UUID) -> uuid.UUID:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            sr = StageRun(
                idea_id=idea_id,
                stage=IdeaStage.EVALUATION.value,
                run_number=1,
                status=StageRunStatus.RUNNING.value,
            )
            session.add(sr)
            await session.flush()
            return sr.id


@pytest.mark.asyncio
async def test_owner_cannot_insert_approval_on_own_idea_rls(perm_fixture):
    """SoD at DB layer: approvals_insert WITH CHECK rejects owner-as-decider."""
    owner_a = perm_fixture["owner_a"]
    idea_a = perm_fixture["idea_a"]
    stage_run_id = await _seed_stage_run(idea_a.id)

    # حتى لو ادّعى الدور reviewer — الـ owner_id يطابق → RLS يرفض
    ctx = RLSContext(user_id=owner_a.id, user_role=UserRole.REVIEWER.value)
    with pytest.raises(DBAPIError) as exc_info:
        async with get_db_session(ctx) as db:
            db.add(
                Approval(
                    stage_run_id=stage_run_id,
                    idea_id=idea_a.id,
                    decided_by=owner_a.id,
                    decision="approved",
                    comment="self approve",
                )
            )
            await db.flush()
    # Prefer RLS / policy violation over unrelated errors
    err = str(exc_info.value).lower()
    assert "policy" in err or "row-level security" in err or "approvals" in err


@pytest.mark.asyncio
async def test_api_helper_blocks_self_approval(perm_fixture):
    owner_a = perm_fixture["owner_a"]
    idea_a = perm_fixture["idea_a"]
    with pytest.raises(HTTPException) as exc:
        assert_not_idea_owner(idea_a, owner_a)
    assert exc.value.status_code == 403
