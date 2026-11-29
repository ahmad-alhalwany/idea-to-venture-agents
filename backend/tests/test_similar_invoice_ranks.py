"""
Similar-ideas must prefer invoice corpus over unrelated IT ticket routing
when both exist with the same embedding_model.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from app.core.security import hash_password
from app.db.models import Idea, IdeaStage, User, UserRole
from app.db.pipeline_ops import set_embedding
from app.db.session import (
    MigrationsSessionLocal,
    RLSContext,
    engine,
    get_db_session,
    migrations_engine,
)
from app.rag.embeddings import MOCK_MODEL, embed_with_meta, format_vector_literal
from app.rag.retrieval import find_similar_ideas


pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def _fresh_pools():
    await engine.dispose()
    await migrations_engine.dispose()
    yield
    await engine.dispose()
    await migrations_engine.dispose()


@pytest.mark.asyncio
async def test_invoice_query_ranks_invoice_above_it_ticket():
    suffix = uuid.uuid4().hex[:8]
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            owner = User(
                email=f"sim_{suffix}@demo.test",
                hashed_password=hash_password("x"),
                full_name="Sim Owner",
                role=UserRole.OWNER.value,
            )
            session.add(owner)
            await session.flush()
            owner_id = owner.id

    ctx = RLSContext(user_id=owner_id, user_role=UserRole.OWNER.value)
    invoice_id = ticket_id = None
    try:
        async with get_db_session(ctx) as db:
            invoice = Idea(
                owner_id=owner_id,
                title="Automated invoice processing with OCR and ERP integration",
                description=(
                    "OCR and NLP extract invoice lines and post them to SAP. "
                    "Cuts processing from 8 minutes to 30 seconds per invoice."
                ),
                current_stage=IdeaStage.INTAKE.value,
            )
            ticket = Idea(
                owner_id=owner_id,
                title="IT ticket routing assistant for service desk",
                description=(
                    "Classifier routes IT support tickets to the right queue. "
                    "Unrelated to invoices or ERP."
                ),
                current_stage=IdeaStage.INTAKE.value,
            )
            db.add_all([invoice, ticket])
            await db.flush()
            invoice_id, ticket_id = invoice.id, ticket.id

            for idea in (invoice, ticket):
                emb = await embed_with_meta(
                    f"{idea.title}\n{idea.description}",
                    force_mock=True,
                )
                await set_embedding(
                    db,
                    idea_id=idea.id,
                    embedding_literal=format_vector_literal(emb.vector),
                    model=MOCK_MODEL,
                    actor_id=owner_id,
                    actor_role=UserRole.OWNER.value,
                )

        query = (
            "Smart invoice processing for small workshops using OCR "
            "to capture supplier invoices into ERP"
        )
        q_emb = await embed_with_meta(query, force_mock=True, task="search_query")
        hits = await find_similar_ideas(
            rls_ctx=ctx,
            query_embedding=q_emb.vector,
            embedding_model=MOCK_MODEL,
            exclude_idea_id=None,
            limit=5,
        )
        assert hits, "expected similar ideas"
        assert hits[0].id == invoice_id, (
            f"top hit should be invoice idea, got {hits[0].title!r} "
            f"(ticket={ticket_id})"
        )
        titles = [h.title for h in hits]
        assert any("invoice" in t.lower() for t in titles)
    finally:
        async with MigrationsSessionLocal() as session:
            async with session.begin():
                await session.execute(
                    text("DELETE FROM ideas WHERE owner_id = :uid"), {"uid": owner_id}
                )
                await session.execute(
                    text("DELETE FROM users WHERE id = :uid"), {"uid": owner_id}
                )
