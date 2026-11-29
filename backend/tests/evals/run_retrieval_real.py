"""
Run retrieval hit@3 using REAL Ollama embeddings; write a separate report.

Usage (from backend/):
  python -m tests.evals.run_retrieval_real

Output:
  tests/evals/results/real/retrieval_hit_at_3.json

CI stays on mock (pytest tests/evals/test_retrieval.py).
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.rag.embeddings import EMBED_DIMS, EMBED_MODEL, embed_text
from tests.evals.test_retrieval import RETRIEVAL_FIXTURES, _cosine

OUT_DIR = Path(__file__).resolve().parent / "results" / "real"
OUT_FILE = OUT_DIR / "retrieval_hit_at_3.json"


async def hit_rate_at_k_real(fixtures: list[dict], k: int = 3) -> dict:
    hits = 0
    cases = []
    for case in fixtures:
        q = case["query"]
        q_emb = await embed_text(
            f"{q['title']}\n\n{q['description']}",
            force_mock=False,
            task="search_query",
            allow_mock_fallback=False,
        )

        scored = []
        for doc in case["corpus"]:
            d_emb = await embed_text(
                f"{doc['title']}\n\n{doc['description']}",
                force_mock=False,
                task="search_document",
                allow_mock_fallback=False,
            )
            scored.append(
                {
                    "id": doc["id"],
                    "similarity": _cosine(q_emb, d_emb),
                }
            )
        scored.sort(key=lambda x: x["similarity"], reverse=True)
        top = scored[:k]
        top_ids = {x["id"] for x in top}
        hit = bool(top_ids & case["relevant_ids"])
        if hit:
            hits += 1
        cases.append(
            {
                "query_id": q["id"],
                "hit": hit,
                "top_k": top,
                "relevant_ids": sorted(case["relevant_ids"]),
            }
        )

    rate = hits / len(fixtures) if fixtures else 0.0
    return {
        "hit_rate_at_3": round(rate, 4),
        "hits": hits,
        "total": len(fixtures),
        "cases": cases,
    }


async def main_async() -> int:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    try:
        report = await hit_rate_at_k_real(RETRIEVAL_FIXTURES, k=3)
    except Exception as exc:
        print(f"ERROR: real embedding failed: {exc}", file=sys.stderr)
        print(
            "Start Ollama and run: ollama pull nomic-embed-text",
            file=sys.stderr,
        )
        return 2

    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "ollama_real",
        "embed_model": EMBED_MODEL,
        "embed_dims": EMBED_DIMS,
        "metric": "hit_rate@3",
        **report,
        "note": (
            "CI uses mock embeddings via pytest tests/evals/test_retrieval.py. "
            "This file is the local real-embedding report."
        ),
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    print(f"\nWrote {OUT_FILE}")
    return 0


def main() -> None:
    raise SystemExit(asyncio.run(main_async()))


if __name__ == "__main__":
    main()
