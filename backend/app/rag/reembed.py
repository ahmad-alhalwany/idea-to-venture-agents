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
from app.rag.embeddings import EMBED_MODEL, embed_text, format_vector_literal
from app.rag.kb_seed import seed_kb_documents


async def reembed_ideas(*, force_mock: bool) -> int:
    updated = 0
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            ideas = (await session.execute(select(Idea))).scalars().all()
            for idea in ideas:
                blob = f"{idea.title}\n\n{idea.description}"
                emb = await embed_text(blob, force_mock=force_mock)
                lit = format_vector_literal(emb)
                await session.execute(
                    text("UPDATE ideas SET embedding = CAST(:emb AS vector) WHERE id = :id"),
                    {"emb": lit, "id": idea.id},
                )
                updated += 1
                print(f"  idea {idea.id} ← {idea.title[:48]}")
    return updated


async def main_async(*, force_mock: bool) -> int:
    mode = "mock" if force_mock else f"ollama/{EMBED_MODEL}"
    print(f"Re-embedding KB + ideas (mode={mode})...")
    if not force_mock:
        # Probe Ollama once
        probe = await embed_text("probe", force_mock=False)
        if len(probe) != 768:
            print("ERROR: unexpected embedding size", file=sys.stderr)
            return 1
        # If Ollama failed silently to mock, warn via checking we got a vector —
        # embed_text already falls back; detect by second call with force_mock and compare
        mock = await embed_text("probe", force_mock=True)
        if probe == mock:
            print(
                "WARNING: Ollama appears unavailable — got mock vectors. "
                "Start Ollama and: ollama pull nomic-embed-text",
                file=sys.stderr,
            )

    n_kb = await seed_kb_documents(force_mock=force_mock)
    print(f"KB chunks upserted: {n_kb}")
    n_ideas = await reembed_ideas(force_mock=force_mock)
    print(f"Ideas updated: {n_ideas}")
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
