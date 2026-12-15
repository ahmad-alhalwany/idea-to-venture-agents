"""Expired guests lose ideas and LangGraph checkpoints. Audit rows stay."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text

from app.core.security import hash_password
from app.db.models import Idea, IdeaStage, User, UserRole
from app.db.session import MigrationsSessionLocal, migrations_engine
from app.demo.cleanup import CHECKPOINT_TABLES, delete_langgraph_threads, purge_expired_guests

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def _fresh_pool():
    await migrations_engine.dispose()
    yield
    await migrations_engine.dispose()


@pytest.mark.asyncio
async def test_delete_threads_does_not_touch_audit_logs():
    session = AsyncMock()
    await delete_langgraph_threads(session, ["thread-a"])
    sqls = [str(call.args[0]) for call in session.execute.await_args_list]
    assert sqls
    assert all("audit_logs" not in sql for sql in sqls)
    assert [table for table in CHECKPOINT_TABLES if any(table in sql for sql in sqls)] == list(
        CHECKPOINT_TABLES
    )


@pytest.mark.asyncio
async def test_purge_removes_checkpoints_and_keeps_audit_row():
    suffix = uuid.uuid4().hex[:8]
    thread_id = f"thread-{suffix}"
    now = datetime.now(timezone.utc)
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            user = User(
                email=f"guest_{suffix}@demo.local",
                hashed_password=hash_password("x"),
                full_name="Expired Guest",
                role=UserRole.OWNER.value,
                is_guest=True,
                is_active=True,
                expires_at=now - timedelta(days=1),
            )
            session.add(user)
            await session.flush()
            idea = Idea(
                owner_id=user.id,
                title=f"Purge me {suffix}",
                description="Guest idea that must disappear with its checkpoint.",
                current_stage=IdeaStage.INTAKE.value,
                langgraph_thread_id=thread_id,
            )
            session.add(idea)
            await session.flush()
            await session.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS checkpoints (
                        thread_id TEXT NOT NULL,
                        checkpoint_ns TEXT NOT NULL DEFAULT '',
                        checkpoint_id TEXT NOT NULL,
                        parent_checkpoint_id TEXT,
                        type TEXT,
                        checkpoint JSONB NOT NULL,
                        metadata JSONB NOT NULL DEFAULT '{}',
                        PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
                    )
                    """
                )
            )
            await session.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS checkpoint_blobs (
                        thread_id TEXT NOT NULL,
                        checkpoint_ns TEXT NOT NULL DEFAULT '',
                        channel TEXT NOT NULL,
                        version TEXT NOT NULL,
                        type TEXT NOT NULL,
                        blob BYTEA,
                        PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
                    )
                    """
                )
            )
            await session.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS checkpoint_writes (
                        thread_id TEXT NOT NULL,
                        checkpoint_ns TEXT NOT NULL DEFAULT '',
                        checkpoint_id TEXT NOT NULL,
                        task_id TEXT NOT NULL,
                        idx INTEGER NOT NULL,
                        channel TEXT NOT NULL,
                        type TEXT,
                        blob BYTEA NOT NULL,
                        task_path TEXT NOT NULL DEFAULT '',
                        PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
                    )
                    """
                )
            )
            await session.execute(
                text(
                    """
                    INSERT INTO checkpoints
                        (thread_id, checkpoint_ns, checkpoint_id, type, checkpoint, metadata)
                    VALUES
                        (:tid, '', 'cp1', 'json', CAST(:ckpt AS jsonb), '{}'::jsonb)
                    ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "tid": thread_id,
                    "ckpt": '{"channel_values": {"title": "Purge me"}}',
                },
            )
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

    purged = await purge_expired_guests(only_user_ids={uid})
    assert purged >= 1

    async with MigrationsSessionLocal() as session:
        idea_left = (
            await session.execute(
                text("SELECT id FROM ideas WHERE id = :id"), {"id": idea_id}
            )
        ).first()
        ckpt_left = (
            await session.execute(
                text("SELECT thread_id FROM checkpoints WHERE thread_id = :tid"),
                {"tid": thread_id},
            )
        ).first()
        audit_left = (
            await session.execute(
                text(
                    "SELECT id FROM audit_logs WHERE idea_id = :idea AND event_type = 'idea_submitted'"
                ),
                {"idea": idea_id},
            )
        ).first()
        user_row = (
            await session.execute(
                text("SELECT is_active, deleted_at FROM users WHERE id = :id"),
                {"id": uid},
            )
        ).one()
    assert idea_left is None
    assert ckpt_left is None
    assert audit_left is not None
    assert user_row.is_active is False
    assert user_row.deleted_at is not None
