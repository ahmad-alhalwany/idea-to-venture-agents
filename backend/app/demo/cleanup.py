"""Delete expired guest users and their ideas (7-day TTL)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select, text

from app.db.models import User
from app.db.session import MigrationsSessionLocal

logger = logging.getLogger(__name__)


async def purge_expired_guests() -> int:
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
                # Child rows referencing ideas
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
