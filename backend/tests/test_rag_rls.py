"""Permission-aware similar-idea retrieval (RLS + pgvector)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from app.core.security import hash_password
from app.db.models import Idea, IdeaStage, User, UserRole
from app.db.session import (
    MigrationsSessionLocal,
    RLSContext,
    engine,
    migrations_engine,
)
from app.rag.embeddings import EMBED_MODEL, MOCK_MODEL, format_vector_literal, mock_embed
from app.rag.retrieval import embed_and_store_idea, find_similar_ideas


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


async def _idea(owner_id, title: str, description: str) -> Idea:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            idea = Idea(
                owner_id=owner_id,
                title=title,
                description=description,
                current_stage=IdeaStage.EVALUATION.value,
            )
            session.add(idea)
            await session.flush()
            await embed_and_store_idea(session, idea, force_mock=True)
            session.expunge(idea)
            return idea


async def _cleanup(*user_ids: uuid.UUID) -> None:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            for uid in user_ids:
                await session.execute(
                    text("DELETE FROM ideas WHERE owner_id = :uid"), {"uid": uid}
                )
                await session.execute(
                    text("DELETE FROM users WHERE id = :uid"), {"uid": uid}
                )


@pytest.mark.asyncio
async def test_owner_similar_search_excludes_other_owners_ideas():
    suffix = uuid.uuid4().hex[:8]
    owner_a = await _user(f"a_{suffix}@rag.test", UserRole.OWNER.value)
    owner_b = await _user(f"b_{suffix}@rag.test", UserRole.OWNER.value)
    try:
        topic = f"solar battery recycling plant {suffix}"
        idea_a1 = await _idea(owner_a.id, f"Solar A1 {suffix}", topic)
        idea_a2 = await _idea(owner_a.id, f"Solar A2 {suffix}", topic + " again")
        idea_b = await _idea(owner_b.id, f"Solar B {suffix}", topic)

        emb = mock_embed(topic)
        ctx_a = RLSContext(user_id=owner_a.id, user_role=UserRole.OWNER.value)
        hits = await find_similar_ideas(
            rls_ctx=ctx_a,
            query_embedding=emb,
            embedding_model=MOCK_MODEL,
            exclude_idea_id=idea_a1.id,
            limit=5,
        )
        hit_ids = {h.id for h in hits}
        assert idea_a2.id in hit_ids
        assert idea_b.id not in hit_ids
    finally:
        await _cleanup(owner_a.id, owner_b.id)


@pytest.mark.asyncio
async def test_reviewer_similar_search_sees_all_owners():
    suffix = uuid.uuid4().hex[:8]
    owner_a = await _user(f"ra_{suffix}@rag.test", UserRole.OWNER.value)
    owner_b = await _user(f"rb_{suffix}@rag.test", UserRole.OWNER.value)
    reviewer = await _user(f"rv_{suffix}@rag.test", UserRole.REVIEWER.value)
    try:
        topic = f"warehouse robot fleet {suffix}"
        idea_a = await _idea(owner_a.id, f"Robot A {suffix}", topic)
        idea_b = await _idea(owner_b.id, f"Robot B {suffix}", topic)
        emb = mock_embed(topic)
        ctx = RLSContext(user_id=reviewer.id, user_role=UserRole.REVIEWER.value)
        hits = await find_similar_ideas(
            rls_ctx=ctx,
            query_embedding=emb,
            embedding_model=MOCK_MODEL,
            exclude_idea_id=None,
            limit=5,
        )
        hit_ids = {h.id for h in hits}
        assert idea_a.id in hit_ids
        assert idea_b.id in hit_ids
    finally:
        await _cleanup(owner_a.id, owner_b.id, reviewer.id)


@pytest.mark.asyncio
async def test_similar_search_skips_other_embedding_model(caplog):
    """nomic query must not rank mock-labeled rows (model-space guard)."""
    import logging

    suffix = uuid.uuid4().hex[:8]
    owner = await _user(f"mix_{suffix}@rag.test", UserRole.OWNER.value)
    try:
        topic = f"invoice OCR automation {suffix}"
        idea_mock = await _idea(owner.id, f"Mock invoice {suffix}", topic)
        idea_nomic = await _idea(owner.id, f"Nomic invoice {suffix}", topic + " SAP")

        # Relabel second row as nomic (same vector space for the test; filter is by model name)
        async with MigrationsSessionLocal() as session:
            async with session.begin():
                lit = format_vector_literal(mock_embed(topic + " SAP"))
                await session.execute(
                    text(
                        """
                        UPDATE ideas
                        SET embedding = CAST(:emb AS vector),
                            embedding_model = :model
                        WHERE id = :id
                        """
                    ),
                    {"emb": lit, "model": EMBED_MODEL, "id": idea_nomic.id},
                )

        emb = mock_embed(topic)
        ctx = RLSContext(user_id=owner.id, user_role=UserRole.OWNER.value)
        with caplog.at_level(logging.WARNING, logger="app.rag.retrieval"):
            hits = await find_similar_ideas(
                rls_ctx=ctx,
                query_embedding=emb,
                embedding_model=EMBED_MODEL,
                exclude_idea_id=None,
                limit=5,
            )
        hit_ids = {h.id for h in hits}
        assert idea_nomic.id in hit_ids
        assert idea_mock.id not in hit_ids
        assert any(
            "Skipping" in r.message and "embedding_model" in r.message
            for r in caplog.records
        )
    finally:
        await _cleanup(owner.id)
