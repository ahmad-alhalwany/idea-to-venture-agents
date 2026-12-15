"""
Permission-aware retrieval (pgvector + RLS)
===========================================
Similar ideas and KB search always go through get_db_session /
MigrationsSessionLocal so RLS policies apply to ideas.

Guard: only compare against rows whose embedding_model matches the
query embedding model — never mix mock and nomic in one ranking.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.pipeline_ops import set_embedding
from app.db.session import RLSContext, get_db_session
from app.rag.embeddings import (
    MOCK_MODEL,
    embed_with_meta,
    format_vector_literal,
    real_embeddings_configured,
)

logger = logging.getLogger(__name__)


@dataclass
class SimilarIdea:
    id: uuid.UUID
    title: str
    similarity: float


@dataclass
class KbHit:
    id: uuid.UUID
    source: str
    chunk_index: int
    content: str
    similarity: float


async def embed_and_store_idea(
    session: AsyncSession,
    idea,
    *,
    force_mock: bool = False,
    actor_id: uuid.UUID | None = None,
    actor_role: str = "owner",
) -> list[float]:
    if not force_mock and not real_embeddings_configured():
        logger.info("Similar-idea embeddings disabled (no OLLAMA_BASE_URL) — not storing a mock vector")
        return []
    blob = f"{idea.title}\n\n{idea.description}"
    result = await embed_with_meta(
        blob, force_mock=force_mock, task="search_document"
    )
    lit = format_vector_literal(result.vector)
    await set_embedding(
        session,
        idea_id=idea.id,
        embedding_literal=lit,
        model=result.model,
        actor_id=actor_id or idea.owner_id,
        actor_role=actor_role,
    )
    return result.vector


# nomic-embed-text: unrelated ideas score ~0.52-0.69, true paraphrases ~0.75-0.93.
# Same cutoff as DUP_SIM_THRESHOLD in tests/evals/test_retrieval.py.
# shortcut: tuned on a 16-case set + QA ideas (no held-out split), re-tune on real data.
SIMILAR_IDEA_MIN_SIM = 0.72


async def find_similar_ideas(
    *,
    rls_ctx: RLSContext,
    query_embedding: list[float],
    embedding_model: str,
    exclude_idea_id: uuid.UUID | None = None,
    limit: int = 5,
    min_similarity: float | None = None,
) -> list[SimilarIdea]:
    """
    Top-k by cosine distance. Runs as app_user with JWT RLS context —
    owners only retrieve their own ideas.
    Only rows with matching embedding_model are ranked.
    """
    lit = format_vector_literal(query_embedding)
    async with get_db_session(rls_ctx) as db:
        params: dict = {"emb": lit, "lim": limit, "model": embedding_model}
        exclude_sql = ""
        if exclude_idea_id is not None:
            exclude_sql = "AND id <> :exclude_id"
            params["exclude_id"] = exclude_idea_id

        skipped = (
            await db.execute(
                text(
                    f"""
                    SELECT COUNT(*) AS n
                    FROM ideas
                    WHERE embedding IS NOT NULL
                      AND embedding_model IS DISTINCT FROM :model
                      {exclude_sql}
                    """
                ),
                params,
            )
        ).scalar_one()
        if skipped:
            logger.warning(
                "Skipping %s idea row(s) with embedding_model != %r "
                "(query model guard)",
                int(skipped),
                embedding_model,
            )

        rows = (
            await db.execute(
                text(
                    f"""
                    SELECT id, title,
                           (1 - (embedding <=> CAST(:emb AS vector))) AS similarity
                    FROM ideas
                    WHERE embedding IS NOT NULL
                      AND embedding_model = :model
                      {exclude_sql}
                    ORDER BY embedding <=> CAST(:emb AS vector)
                    LIMIT :lim
                    """
                ),
                params,
            )
        ).mappings().all()
        return [
            SimilarIdea(
                id=row["id"],
                title=row["title"],
                similarity=float(row["similarity"]),
            )
            for row in rows
            if min_similarity is None or float(row["similarity"]) >= min_similarity
        ]


async def search_kb(
    *,
    rls_ctx: RLSContext,
    query_embedding: list[float],
    embedding_model: str,
    limit: int = 4,
) -> list[KbHit]:
    lit = format_vector_literal(query_embedding)
    async with get_db_session(rls_ctx) as db:
        params = {"emb": lit, "lim": limit, "model": embedding_model}

        skipped = (
            await db.execute(
                text(
                    """
                    SELECT COUNT(*) AS n
                    FROM kb_chunks
                    WHERE embedding IS NOT NULL
                      AND embedding_model IS DISTINCT FROM :model
                    """
                ),
                params,
            )
        ).scalar_one()
        if skipped:
            logger.warning(
                "Skipping %s kb_chunks row(s) with embedding_model != %r "
                "(query model guard)",
                int(skipped),
                embedding_model,
            )

        rows = (
            await db.execute(
                text(
                    """
                    SELECT id, source, chunk_index, content,
                           (1 - (embedding <=> CAST(:emb AS vector))) AS similarity
                    FROM kb_chunks
                    WHERE embedding IS NOT NULL
                      AND embedding_model = :model
                    ORDER BY embedding <=> CAST(:emb AS vector)
                    LIMIT :lim
                    """
                ),
                params,
            )
        ).mappings().all()
        return [
            KbHit(
                id=row["id"],
                source=row["source"],
                chunk_index=int(row["chunk_index"]),
                content=row["content"],
                similarity=float(row["similarity"]),
            )
            for row in rows
        ]


async def retrieve_for_idea(
    *,
    rls_ctx: RLSContext,
    title: str,
    description: str,
    idea_id: uuid.UUID | None = None,
    force_mock: bool = False,
) -> tuple[list[SimilarIdea], list[KbHit], list[float]]:
    if not force_mock and not real_embeddings_configured():
        return [], [], []
    result = await embed_with_meta(
        f"{title}\n\n{description}",
        force_mock=force_mock,
        task="search_query",
    )
    similar = await find_similar_ideas(
        rls_ctx=rls_ctx,
        query_embedding=result.vector,
        embedding_model=result.model,
        exclude_idea_id=idea_id,
        limit=5,
        # mock vectors live on a different similarity scale (offline/CI only)
        min_similarity=None if result.model == MOCK_MODEL else SIMILAR_IDEA_MIN_SIM,
    )
    kb = await search_kb(
        rls_ctx=rls_ctx,
        query_embedding=result.vector,
        embedding_model=result.model,
        limit=4,
    )
    return similar, kb, result.vector
