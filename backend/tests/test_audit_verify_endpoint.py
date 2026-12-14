"""Audit verify uses verify_audit_chain() server-side."""

from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.security import create_access_token, hash_password
from app.db.models import Idea, IdeaStage, User, UserRole
from app.db.session import MigrationsSessionLocal, migrations_engine, engine
from app.main import app

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def _fresh_pools():
    await engine.dispose()
    await migrations_engine.dispose()
    yield
    await engine.dispose()
    await migrations_engine.dispose()


@pytest.mark.asyncio
async def test_audit_verify_ok_for_owner():
    suffix = uuid.uuid4().hex[:8]
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            user = User(
                email=f"aud_{suffix}@demo.local",
                hashed_password=hash_password("x"),
                full_name="Audit Owner",
                role=UserRole.OWNER.value,
            )
            session.add(user)
            await session.flush()
            idea = Idea(
                owner_id=user.id,
                title="Audit probe",
                description="Idea used to authorize audit verify endpoint access.",
                current_stage=IdeaStage.INTAKE.value,
            )
            session.add(idea)
            await session.flush()
            await session.execute(
                text(
                    """
                    INSERT INTO audit_logs
                        (actor_user_id, event_type, idea_id, meta)
                    VALUES
                        (:actor, 'idea_submitted', :idea, '{}'::jsonb)
                    """
                ),
                {"actor": str(user.id), "idea": str(idea.id)},
            )
            uid, idea_id = user.id, idea.id

    token = create_access_token({"sub": str(uid), "role": "owner"})
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.post(
                f"/ideas/{idea_id}/audit/verify",
                headers={"Authorization": f"Bearer {token}"},
            )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["ok"] is True
        assert "intact" in body["detail"].lower() or "checked" in body["detail"].lower()
    finally:
        async with MigrationsSessionLocal() as session:
            async with session.begin():
                await session.execute(
                    text("DELETE FROM audit_logs WHERE idea_id = :idea"),
                    {"idea": idea_id},
                )
                await session.execute(
                    text("DELETE FROM ideas WHERE id = :idea"),
                    {"idea": idea_id},
                )
                await session.execute(
                    text("DELETE FROM users WHERE id = :uid"),
                    {"uid": uid},
                )
