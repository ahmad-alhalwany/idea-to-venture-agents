"""Guest A cannot read guest B ideas via RLS."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text

from app.core.security import hash_password
from app.db.models import Idea, IdeaStage, User, UserRole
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


async def _cleanup(*uids: uuid.UUID) -> None:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            for uid in uids:
                await session.execute(
                    text(
                        "DELETE FROM ideas WHERE owner_id = :uid"
                    ),
                    {"uid": uid},
                )
                await session.execute(
                    text("DELETE FROM users WHERE id = :uid"),
                    {"uid": uid},
                )


@pytest.mark.asyncio
async def test_guest_a_cannot_read_guest_b_idea():
    suffix = uuid.uuid4().hex[:8]
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            a = User(
                email=f"ga_{suffix}@demo.local",
                hashed_password=hash_password("x"),
                full_name="Guest A",
                role=UserRole.OWNER.value,
                is_guest=True,
            )
            b = User(
                email=f"gb_{suffix}@demo.local",
                hashed_password=hash_password("x"),
                full_name="Guest B",
                role=UserRole.OWNER.value,
                is_guest=True,
            )
            session.add_all([a, b])
            await session.flush()
            idea_b = Idea(
                owner_id=b.id,
                title="Secret idea from B",
                description="Should not be visible to guest A under RLS isolation.",
                current_stage=IdeaStage.INTAKE.value,
                is_example=False,
            )
            session.add(idea_b)
            await session.flush()
            a_id, b_id, idea_id = a.id, b.id, idea_b.id

    try:
        ctx_a = RLSContext(user_id=a_id, user_role=UserRole.OWNER.value, is_guest=True)
        async with get_db_session(ctx_a) as db:
            found = (
                await db.execute(select(Idea).where(Idea.id == idea_id))
            ).scalar_one_or_none()
            assert found is None

        ctx_b = RLSContext(user_id=b_id, user_role=UserRole.OWNER.value, is_guest=True)
        async with get_db_session(ctx_b) as db:
            found = (
                await db.execute(select(Idea).where(Idea.id == idea_id))
            ).scalar_one_or_none()
            assert found is not None
            assert found.title.startswith("Secret")
    finally:
        await _cleanup(a_id, b_id)


@pytest.mark.asyncio
async def test_example_idea_readable_by_guest():
    suffix = uuid.uuid4().hex[:8]
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            owner = User(
                email=f"ex_{suffix}@demo.local",
                hashed_password=hash_password("x"),
                full_name="Example Owner",
                role=UserRole.OWNER.value,
            )
            guest = User(
                email=f"gex_{suffix}@demo.local",
                hashed_password=hash_password("x"),
                full_name="Guest",
                role=UserRole.OWNER.value,
                is_guest=True,
            )
            session.add_all([owner, guest])
            await session.flush()
            idea = Idea(
                owner_id=owner.id,
                title="Public example",
                description="Browsable example idea for any authenticated guest user.",
                current_stage=IdeaStage.VENTURE_READY.value,
                is_example=True,
            )
            session.add(idea)
            await session.flush()
            owner_id, guest_id, idea_id = owner.id, guest.id, idea.id

    try:
        ctx = RLSContext(user_id=guest_id, user_role=UserRole.OWNER.value, is_guest=True)
        async with get_db_session(ctx) as db:
            found = (
                await db.execute(select(Idea).where(Idea.id == idea_id))
            ).scalar_one_or_none()
            assert found is not None
            assert found.is_example is True
    finally:
        await _cleanup(owner_id, guest_id)
