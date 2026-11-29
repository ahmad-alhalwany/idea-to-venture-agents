"""
Permission-aware retrieval (pgvector + RLS)
===========================================
Similar ideas and KB search always go through get_db_session /
MigrationsSessionLocal so RLS policies apply to ideas.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Idea, KbChunk
from app.db.session import RLSContext, get_db_session
from app.rag.embeddings import embed_with_meta, format_vector_literal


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
    idea: Idea,
    *,
    force_mock: bool = False,
) -> list[float]:
    blob = f"{idea.title}\n\n{idea.description}"
    result = await embed_with_meta(
        blob, force_mock=force_mock, task="search_document"
    )
    lit = format_vector_literal(result.vector)
    await session.execute(
        text(
            """
            UPDATE ideas
            SET embedding = CAST(:emb AS vector),
                embedding_model = :model
            WHERE id = :id
            """
        ),
        {"emb": lit, "model": result.model, "id": idea.id},
    )
    return result.vector


async def find_similar_ideas(
    *,
    rls_ctx: RLSContext,
    query_embedding: list[float],
    exclude_idea_id: uuid.UUID | None = None,
    limit: int = 5,
) -> list[SimilarIdea]:
    """
    Top-k by cosine distance. Runs as app_user with JWT RLS context —
    owners only retrieve their own ideas.
    """
    lit = format_vector_literal(query_embedding)
    async with get_db_session(rls_ctx) as db:
        params: dict = {"emb": lit, "lim": limit}
        exclude_sql = ""
        if exclude_idea_id is not None:
            exclude_sql = "AND id <> :exclude_id"
            params["exclude_id"] = exclude_idea_id
        rows = (
            await db.execute(
                text(
                    f"""
                    SELECT id, title,
                           (1 - (embedding <=> CAST(:emb AS vector))) AS similarity
                    FROM ideas
                    WHERE embedding IS NOT NULL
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
        ]


async def search_kb(
    *,
    rls_ctx: RLSContext,
    query_embedding: list[float],
    limit: int = 4,
) -> list[KbHit]:
    lit = format_vector_literal(query_embedding)
    async with get_db_session(rls_ctx) as db:
        rows = (
            await db.execute(
                text(
                    """
                    SELECT id, source, chunk_index, content,
                           (1 - (embedding <=> CAST(:emb AS vector))) AS similarity
                    FROM kb_chunks
                    WHERE embedding IS NOT NULL
                    ORDER BY embedding <=> CAST(:emb AS vector)
                    LIMIT :lim
                    """
                ),
                {"emb": lit, "lim": limit},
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
    result = await embed_with_meta(
        f"{title}\n\n{description}",
        force_mock=force_mock,
        task="search_query",
    )
    similar = await find_similar_ideas(
        rls_ctx=rls_ctx,
        query_embedding=result.vector,
        exclude_idea_id=idea_id,
        limit=5,
    )
    kb = await search_kb(rls_ctx=rls_ctx, query_embedding=result.vector, limit=4)
    return similar, kb, result.vector
