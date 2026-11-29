"""
System pipeline writes — SECURITY DEFINER wrappers
==================================================
Owners must not UPDATE ideas directly (gate bypass). All pipeline
mutations go through migrator-owned functions that enforce role checks.
"""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def bind_thread(
    session: AsyncSession,
    *,
    idea_id: uuid.UUID,
    thread_id: str,
    actor_id: uuid.UUID,
    actor_role: str,
) -> None:
    await session.execute(
        text(
            """
            SELECT pipeline_bind_thread(
                CAST(:idea_id AS uuid),
                :thread_id,
                CAST(:actor_id AS uuid),
                :actor_role
            )
            """
        ),
        {
            "idea_id": str(idea_id),
            "thread_id": thread_id,
            "actor_id": str(actor_id),
            "actor_role": actor_role,
        },
    )


async def advance_stage(
    session: AsyncSession,
    *,
    idea_id: uuid.UUID,
    from_stage: str,
    to_stage: str,
    actor_id: uuid.UUID,
    actor_role: str,
) -> None:
    await session.execute(
        text(
            """
            SELECT pipeline_advance_stage(
                CAST(:idea_id AS uuid),
                :from_stage,
                :to_stage,
                CAST(:actor_id AS uuid),
                :actor_role
            )
            """
        ),
        {
            "idea_id": str(idea_id),
            "from_stage": from_stage,
            "to_stage": to_stage,
            "actor_id": str(actor_id),
            "actor_role": actor_role,
        },
    )


async def set_embedding(
    session: AsyncSession,
    *,
    idea_id: uuid.UUID,
    embedding_literal: str,
    model: str,
    actor_id: uuid.UUID,
    actor_role: str,
) -> None:
    await session.execute(
        text(
            """
            SELECT pipeline_set_embedding(
                CAST(:idea_id AS uuid),
                CAST(:emb AS vector),
                :model,
                CAST(:actor_id AS uuid),
                :actor_role
            )
            """
        ),
        {
            "idea_id": str(idea_id),
            "emb": embedding_literal,
            "model": model,
            "actor_id": str(actor_id),
            "actor_role": actor_role,
        },
    )
