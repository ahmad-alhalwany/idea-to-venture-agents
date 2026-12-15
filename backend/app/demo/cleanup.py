"""Delete expired guest users and their ideas (7-day TTL)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select, text

from app.db.models import User
from app.db.session import MigrationsSessionLocal

logger = logging.getLogger(__name__)

# LangGraph PostgresSaver. Delete writes before blobs before checkpoints.
CHECKPOINT_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")


async def delete_langgraph_threads(session, thread_ids: list[str]) -> None:
    """Remove checkpoint rows for these thread ids. Does not touch audit_logs."""
    ids = [t for t in thread_ids if t]
    if not ids:
        return
    for table in CHECKPOINT_TABLES:
        await session.execute(
            text(
                f"DELETE FROM {table} WHERE thread_id = ANY(CAST(:ids AS text[]))"
            ),
            {"ids": ids},
        )


async def purge_expired_guests(only_user_ids: set | None = None) -> int:
    """
    Soft-delete expired guests and hard-delete their ideas/cascades via SQL.
    Returns number of guests purged.
    """
    now = datetime.now(timezone.utc)
    purged = 0
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            guests = (
                await session.execute(
                    select(User).where(
                        User.is_guest == True,  # noqa: E712
                        User.expires_at != None,  # noqa: E711
                        User.expires_at < now,
                        User.deleted_at == None,  # noqa: E711
                    )
                )
            ).scalars().all()
            for g in guests:
                if only_user_ids is not None and g.id not in only_user_ids:
                    continue
                thread_rows = (
                    await session.execute(
                        text(
                            """
                            SELECT langgraph_thread_id AS thread_id
                            FROM ideas
                            WHERE owner_id = :uid
                              AND langgraph_thread_id IS NOT NULL
                            UNION
                            SELECT sr.id::text AS thread_id
                            FROM stage_runs sr
                            JOIN ideas i ON i.id = sr.idea_id
                            WHERE i.owner_id = :uid
                            """
                        ),
                        {"uid": g.id},
                    )
                ).all()
                await delete_langgraph_threads(
                    session, [row.thread_id for row in thread_rows]
                )
                # Child rows referencing ideas. audit_logs stay (immutable hash chain).
                await session.execute(
                    text(
                        """
                        DELETE FROM evidence_claims
                        WHERE idea_id IN (SELECT id FROM ideas WHERE owner_id = :uid)
                        """
                    ),
                    {"uid": g.id},
                )
                await session.execute(
                    text(
                        """
                        DELETE FROM guardrail_events
                        WHERE idea_id IN (SELECT id FROM ideas WHERE owner_id = :uid)
                        """
                    ),
                    {"uid": g.id},
                )
                await session.execute(
                    text(
                        """
                        DELETE FROM intake_owner_answers
                        WHERE idea_id IN (SELECT id FROM ideas WHERE owner_id = :uid)
                        """
                    ),
                    {"uid": g.id},
                )
                await session.execute(
                    text(
                        """
                        DELETE FROM approvals
                        WHERE idea_id IN (SELECT id FROM ideas WHERE owner_id = :uid)
                        """
                    ),
                    {"uid": g.id},
                )
                await session.execute(
                    text(
                        """
                        DELETE FROM llm_calls
                        WHERE stage_run_id IN (
                            SELECT sr.id FROM stage_runs sr
                            JOIN ideas i ON i.id = sr.idea_id
                            WHERE i.owner_id = :uid
                        )
                        """
                    ),
                    {"uid": g.id},
                )
                await session.execute(
                    text(
                        """
                        DELETE FROM stage_runs
                        WHERE idea_id IN (SELECT id FROM ideas WHERE owner_id = :uid)
                        """
                    ),
                    {"uid": g.id},
                )
                await session.execute(
                    text("DELETE FROM ideas WHERE owner_id = :uid"),
                    {"uid": g.id},
                )
                g.deleted_at = now
                g.is_active = False
                purged += 1
    if purged:
        logger.info("Purged %s expired guest user(s)", purged)
    return purged
