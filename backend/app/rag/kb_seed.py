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
from app.rag.embeddings import embed_text, format_vector_literal

KB_DIR = Path(__file__).resolve().parents[2] / "data" / "kb"


async def seed_kb_documents(*, force_mock: bool = True) -> int:
    """
    Returns number of chunks upserted.
    force_mock=True keeps CI/$0 offline deterministic.
    """
    if not KB_DIR.exists():
        return 0

    upserted = 0
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            for path in sorted(KB_DIR.glob("*.md")):
                source = path.name
                raw = path.read_text(encoding="utf-8")
                pieces = chunk_text(raw)
                # wipe existing chunks for this source then re-insert
                await session.execute(
                    text("DELETE FROM kb_chunks WHERE source = :src"),
                    {"src": source},
                )
                for idx, piece in enumerate(pieces):
                    emb = await embed_text(piece, force_mock=force_mock)
                    lit = format_vector_literal(emb)
                    await session.execute(
                        text(
                            """
                            INSERT INTO kb_chunks (source, chunk_index, content, embedding)
                            VALUES (:src, :idx, :content, CAST(:emb AS vector))
                            """
                        ),
                        {
                            "src": source,
                            "idx": idx,
                            "content": piece,
                            "emb": lit,
                        },
                    )
                    upserted += 1
    return upserted


async def kb_chunk_count() -> int:
    async with MigrationsSessionLocal() as session:
        return int(
            (await session.execute(select(KbChunk.id))).scalars().all().__len__()
        )
