"""
Seed kb_chunks from backend/data/kb/*.md (idempotent).
Uses migrator session (BYPASSRLS) so RLS insert policies do not block bootstrap.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select, text

from app.db.models import KbChunk
from app.db.session import MigrationsSessionLocal
from app.rag.chunking import chunk_text
from app.rag.embeddings import embed_with_meta, format_vector_literal

KB_DIR = Path(__file__).resolve().parents[2] / "data" / "kb"


async def seed_kb_documents(
    *,
    force_mock: bool = True,
    allow_mock_fallback: bool | None = None,
) -> int:
    """
    Returns number of chunks upserted.
    force_mock=True keeps CI/$0 offline deterministic.
    """
    if not KB_DIR.exists():
        return 0

    # Startup seed may fall back; real reembed passes allow_mock_fallback=False.
    if allow_mock_fallback is None:
        allow_mock_fallback = True

    upserted = 0
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            for path in sorted(KB_DIR.glob("*.md")):
                source = path.name
                raw = path.read_text(encoding="utf-8")
                pieces = chunk_text(raw)
                await session.execute(
                    text("DELETE FROM kb_chunks WHERE source = :src"),
                    {"src": source},
                )
                for idx, piece in enumerate(pieces):
                    result = await embed_with_meta(
                        piece,
                        force_mock=force_mock,
                        task="search_document",
                        allow_mock_fallback=allow_mock_fallback,
                    )
                    lit = format_vector_literal(result.vector)
                    await session.execute(
                        text(
                            """
                            INSERT INTO kb_chunks
                                (source, chunk_index, content, embedding, embedding_model)
                            VALUES
                                (:src, :idx, :content, CAST(:emb AS vector), :model)
                            """
                        ),
                        {
                            "src": source,
                            "idx": idx,
                            "content": piece,
                            "emb": lit,
                            "model": result.model,
                        },
                    )
                    upserted += 1
    return upserted


async def kb_chunk_count() -> int:
    async with MigrationsSessionLocal() as session:
        return int(
            (await session.execute(select(KbChunk.id))).scalars().all().__len__()
        )
