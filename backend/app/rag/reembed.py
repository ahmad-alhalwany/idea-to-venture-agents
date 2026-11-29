"""
One-shot: regenerate REAL (or mock) embeddings for all ideas + KB.

Usage (from backend/):
  python -m app.rag.reembed              # Ollama nomic-embed-text
  python -m app.rag.reembed --mock       # deterministic mock (CI)
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy import select, text

from app.db.models import Idea
from app.db.session import MigrationsSessionLocal, migrations_engine
from app.rag.embeddings import EMBED_MODEL, MOCK_MODEL, embed_with_meta, format_vector_literal
from app.rag.kb_seed import seed_kb_documents


async def reembed_ideas(*, force_mock: bool) -> int:
    updated = 0
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            ideas = (await session.execute(select(Idea))).scalars().all()
            for idea in ideas:
                blob = f"{idea.title}\n\n{idea.description}"
                result = await embed_with_meta(
                    blob,
                    force_mock=force_mock,
                    task="search_document",
                    allow_mock_fallback=force_mock,  # real mode: never silent mock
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
                updated += 1
                print(f"  idea {idea.id} ← {idea.title[:48]} [{result.model}]")
    return updated


async def report_embedding_models() -> None:
    async with MigrationsSessionLocal() as session:
        idea_rows = (
            await session.execute(
                text(
                    """
                    SELECT COALESCE(embedding_model, '(null)') AS model,
                           COUNT(*) AS n,
                           COUNT(embedding) AS with_vec
                    FROM ideas
                    GROUP BY 1
                    ORDER BY 1
                    """
                )
            )
        ).mappings().all()
        kb_rows = (
            await session.execute(
                text(
                    """
                    SELECT COALESCE(embedding_model, '(null)') AS model,
                           COUNT(*) AS n,
                           COUNT(embedding) AS with_vec
                    FROM kb_chunks
                    GROUP BY 1
                    ORDER BY 1
                    """
                )
            )
        ).mappings().all()
    print("ideas by embedding_model:", [dict(r) for r in idea_rows])
    print("kb_chunks by embedding_model:", [dict(r) for r in kb_rows])


async def main_async(*, force_mock: bool) -> int:
    mode = MOCK_MODEL if force_mock else f"ollama/{EMBED_MODEL}"
    print(f"Re-embedding KB + ideas (mode={mode})...")
    if not force_mock:
        probe = await embed_with_meta(
            "probe", force_mock=False, allow_mock_fallback=False
        )
        if len(probe.vector) != 768 or probe.model != EMBED_MODEL:
            print("ERROR: Ollama probe failed", file=sys.stderr)
            return 1
        print(f"Ollama probe ok (model={probe.model})")

    n_kb = await seed_kb_documents(force_mock=force_mock, allow_mock_fallback=force_mock)
    print(f"KB chunks upserted: {n_kb}")
    n_ideas = await reembed_ideas(force_mock=force_mock)
    print(f"Ideas updated: {n_ideas}")
    await report_embedding_models()
    await migrations_engine.dispose()
    print("Done.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Re-embed ideas + KB")
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Use deterministic mock embeddings (no Ollama)",
    )
    args = parser.parse_args()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    raise SystemExit(asyncio.run(main_async(force_mock=args.mock)))


if __name__ == "__main__":
    main()
