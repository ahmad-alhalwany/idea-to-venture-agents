"""
Run retrieval hit@1 / hit@3 / MRR + false-positive rate using REAL Ollama embeddings.

Usage (from backend/):
  python -m tests.evals.run_retrieval_real

Outputs:
  tests/evals/results/real/retrieval_hit_at_3.json   (gitignored, full dump)
  docs/notes/retrieval-real-summary.md               (git-tracked summary)

CI stays on mock (pytest tests/evals/test_retrieval.py).
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.rag.embeddings import (
    EMBED_DIMS,
    EMBED_MODEL,
    MOCK_MODEL,
    cosine_similarity,
    embed_with_meta,
    looks_like_mock,
)
from tests.evals.test_retrieval import (
    DUP_SIM_THRESHOLD,
    RETRIEVAL_FIXTURES,
    fixture_type_counts,
    is_false_positive,
)

OUT_DIR = Path(__file__).resolve().parent / "results" / "real"
OUT_FILE = OUT_DIR / "retrieval_hit_at_3.json"
# Repo-root docs/notes — tracked in git (not under results/)
SUMMARY_FILE = (
    Path(__file__).resolve().parents[3] / "docs" / "notes" / "retrieval-real-summary.md"
)


async def _embed_pair(title: str, description: str, *, task: str) -> tuple[list[float], str]:
    text = f"{title}\n\n{description}"
    result = await embed_with_meta(
        text,
        force_mock=False,
        task=task,
        allow_mock_fallback=False,
    )
    if result.model == MOCK_MODEL or looks_like_mock(text, result.vector):
        raise RuntimeError(
            f"Mock contamination in real eval ({task}): model={result.model}"
        )
    return result.vector, result.model


def _doc_by_id(case: dict, doc_id: str) -> dict | None:
    for doc in case["corpus"]:
        if doc["id"] == doc_id:
            return doc
    return None


def _first_relevant_rank(scored: list[dict], relevant: set[str]) -> int | None:
    for i, item in enumerate(scored, start=1):
        if item["id"] in relevant:
            return i
    return None


def _empty_bucket() -> dict:
    return {
        "total": 0,
        "hit_eligible": 0,
        "hits_at_1": 0,
        "hits_at_3": 0,
        "rr_sum": 0.0,
        "fp_eligible": 0,
        "fps": 0,
    }


async def evaluate_real(fixtures: list[dict], k: int = 3) -> dict:
    hits_at_1 = 0
    hits_at_3 = 0
    hit_eligible = 0
    rr_sum = 0.0
    fps = 0
    fp_eligible = 0
    cases = []
    misranks: list[dict] = []
    by_type: dict[str, dict] = {}

    for case in fixtures:
        ctype = case["case_type"]
        bucket = by_type.setdefault(ctype, _empty_bucket())
        bucket["total"] += 1

        q = case["query"]
        q_emb, q_model = await _embed_pair(
            q["title"], q["description"], task="search_query"
        )

        scored = []
        models_used = {q_model}
        for doc in case["corpus"]:
            d_emb, d_model = await _embed_pair(
                doc["title"], doc["description"], task="search_document"
            )
            models_used.add(d_model)
            scored.append(
                {
                    "id": doc["id"],
                    "similarity": cosine_similarity(q_emb, d_emb),
                }
            )
        if models_used != {EMBED_MODEL}:
            raise RuntimeError(
                f"Mixed embedding models in case {q['id']}: {models_used}"
            )
        scored.sort(key=lambda x: x["similarity"], reverse=True)
        top = scored[:k]
        top_ids = {x["id"] for x in top}
        relevant = set(case.get("relevant_ids") or [])
        hard = set(case.get("hard_negative_ids") or [])
        scored_tuples = [(x["id"], x["similarity"]) for x in scored]

        hit1 = None
        hit3 = None
        reciprocal_rank = None
        if relevant:
            hit_eligible += 1
            bucket["hit_eligible"] += 1
            hit1 = bool(scored) and scored[0]["id"] in relevant
            hit3 = bool(top_ids & relevant)
            rank = _first_relevant_rank(scored, relevant)
            reciprocal_rank = (1.0 / rank) if rank else 0.0
            rr_sum += reciprocal_rank
            bucket["rr_sum"] += reciprocal_rank
            if hit1:
                hits_at_1 += 1
                bucket["hits_at_1"] += 1
            if hit3:
                hits_at_3 += 1
                bucket["hits_at_3"] += 1

        fp = False
        if hard:
            fp_eligible += 1
            bucket["fp_eligible"] += 1
            fp = is_false_positive(
                scored_tuples,
                relevant_ids=relevant,
                hard_negative_ids=hard,
                threshold=DUP_SIM_THRESHOLD,
            )
            if fp:
                fps += 1
                bucket["fps"] += 1

            # Wrong idea ranked above correct: explain with both texts + scores
            if relevant and fp:
                best_rel_id = max(
                    (x for x in scored if x["id"] in relevant),
                    key=lambda x: x["similarity"],
                )
                best_hard = max(
                    (x for x in scored if x["id"] in hard),
                    key=lambda x: x["similarity"],
                )
                if best_hard["similarity"] > best_rel_id["similarity"]:
                    wrong = _doc_by_id(case, best_hard["id"])
                    right = _doc_by_id(case, best_rel_id["id"])
                    detail = {
                        "query_id": q["id"],
                        "case_type": ctype,
                        "query": {
                            "title": q["title"],
                            "description": q["description"],
                        },
                        "wrong_above": {
                            "id": best_hard["id"],
                            "similarity": round(best_hard["similarity"], 4),
                            "title": wrong["title"] if wrong else best_hard["id"],
                            "description": wrong["description"] if wrong else "",
                        },
                        "correct_below": {
                            "id": best_rel_id["id"],
                            "similarity": round(best_rel_id["similarity"], 4),
                            "title": right["title"] if right else best_rel_id["id"],
                            "description": right["description"] if right else "",
                        },
                    }
                    misranks.append(detail)

        cases.append(
            {
                "query_id": q["id"],
                "case_type": ctype,
                "hit_at_1": hit1,
                "hit_at_3": hit3,
                "reciprocal_rank": (
                    round(reciprocal_rank, 4) if reciprocal_rank is not None else None
                ),
                "false_positive": fp,
                "hard_neg_in_top_k": bool(top_ids & hard),
                "top_k": [
                    {"id": x["id"], "similarity": round(x["similarity"], 4)}
                    for x in top
                ],
                "relevant_ids": sorted(relevant),
                "hard_negative_ids": sorted(hard),
            }
        )

    def _rate(n: int, d: int) -> float | None:
        return round(n / d, 4) if d else None

    type_summary = {}
    for ctype, b in by_type.items():
        type_summary[ctype] = {
            "total": b["total"],
            "hit_rate_at_1": _rate(b["hits_at_1"], b["hit_eligible"]),
            "hit_rate_at_3": _rate(b["hits_at_3"], b["hit_eligible"]),
            "mrr": (
                round(b["rr_sum"] / b["hit_eligible"], 4) if b["hit_eligible"] else None
            ),
            "hits_at_1": b["hits_at_1"],
            "hits_at_3": b["hits_at_3"],
            "hit_eligible": b["hit_eligible"],
            "false_positive_rate": _rate(b["fps"], b["fp_eligible"]),
            "fps": b["fps"],
            "fp_eligible": b["fp_eligible"],
        }

    return {
        "hit_rate_at_1": _rate(hits_at_1, hit_eligible),
        "hit_rate_at_3": _rate(hits_at_3, hit_eligible),
        "mrr": round(rr_sum / hit_eligible, 4) if hit_eligible else None,
        "hits_at_1": hits_at_1,
        "hits_at_3": hits_at_3,
        "hit_eligible": hit_eligible,
        "false_positive_rate": _rate(fps, fp_eligible),
        "false_positives": fps,
        "fp_eligible": fp_eligible,
        "dup_sim_threshold": DUP_SIM_THRESHOLD,
        "total_cases": len(fixtures),
        "case_type_counts": fixture_type_counts(fixtures),
        "by_case_type": type_summary,
        "misranks": misranks,
        "cases": cases,
    }


def _print_misranks(misranks: list[dict]) -> None:
    if not misranks:
        print("\nNo misranks (no hard_negative outranked a relevant).", flush=True)
        return
    print(f"\n=== Misranks ({len(misranks)}): wrong idea above correct ===\n", flush=True)
    for i, m in enumerate(misranks, start=1):
        w = m["wrong_above"]
        c = m["correct_below"]
        q = m["query"]
        print(f"--- {i}. {m['query_id']} ({m['case_type']}) ---", flush=True)
        print(f"QUERY: {q['title']}", flush=True)
        print(f"       {q['description']}", flush=True)
        print(
            f"WRONG  sim={w['similarity']:.4f}  [{w['id']}] {w['title']}",
            flush=True,
        )
        print(f"       {w['description']}", flush=True)
        print(
            f"RIGHT  sim={c['similarity']:.4f}  [{c['id']}] {c['title']}",
            flush=True,
        )
        print(f"       {c['description']}\n", flush=True)


def _write_summary(payload: dict) -> None:
    by = payload["by_case_type"]
    para = by.get("paraphrase", {})
    cross = by.get("cross_lingual", {})
    neg = by.get("same_domain_negative", {})
    lines = [
        "# Retrieval real-eval summary (Ollama)",
        "",
        f"- **created_at:** `{payload['created_at']}`",
        f"- **mode / model:** `{payload['mode']}` / `{payload['embed_model']}` @ {payload['embed_dims']}d",
        f"- **total cases:** {payload['total_cases']} ("
        + " · ".join(
            f"{k} {v}" for k, v in sorted(payload["case_type_counts"].items())
        )
        + ")",
        "",
        "## Overall (positive cases = paraphrase + cross_lingual)",
        "",
        f"| Metric | Value |",
        f"|---|---|",
        f"| hit@1 | **{payload['hit_rate_at_1']}** ({payload['hits_at_1']}/{payload['hit_eligible']}) |",
        f"| hit@3 | **{payload['hit_rate_at_3']}** ({payload['hits_at_3']}/{payload['hit_eligible']}) |",
        f"| MRR | **{payload['mrr']}** |",
        f"| false_positive_rate | **{payload['false_positive_rate']}** "
        f"({payload['false_positives']}/{payload['fp_eligible']}) |",
        f"| dup_sim_threshold | {payload['dup_sim_threshold']} |",
        "",
        "## By case type",
        "",
        "| Type | n | hit@1 | hit@3 | MRR | FP rate |",
        "|---|---|---|---|---|---|",
        f"| paraphrase | {para.get('total')} | {para.get('hit_rate_at_1')} | "
        f"{para.get('hit_rate_at_3')} | {para.get('mrr')} | {para.get('false_positive_rate')} |",
        f"| cross_lingual | {cross.get('total')} | {cross.get('hit_rate_at_1')} | "
        f"{cross.get('hit_rate_at_3')} | {cross.get('mrr')} | {cross.get('false_positive_rate')} |",
        f"| same_domain_negative | {neg.get('total')} | — | — | — | "
        f"{neg.get('false_positive_rate')} |",
        "",
        "## Misranks (wrong above correct)",
        "",
    ]
    misranks = payload.get("misranks") or []
    if not misranks:
        lines.append("_None in this run._")
    else:
        for m in misranks:
            w, c = m["wrong_above"], m["correct_below"]
            lines.append(
                f"- **{m['query_id']}** ({m['case_type']}): "
                f"wrong `{w['id']}` sim={w['similarity']} "
                f"> correct `{c['id']}` sim={c['similarity']}"
            )
    lines += [
        "",
        "## Before vs after (mock/real contamination fix)",
        "",
        "| Metric | Before | After |",
        "|---|---|---|",
        "| paraphrase hit@1 / FP | 0.8333 / 0.1667 | 1.0 / 0.0 |",
        "| q-invoice top sims | ~0.02–0.04 | ~0.85–0.93 |",
        "",
        "## Root cause",
        "",
        "Cosine ~0.02–0.04 = mock↔nomic space mix. Prefixes + L2 + cosine were fine; "
        "fixed via `embedding_model`, `/api/embed`, mock-fingerprint guard, and reembed. "
        "See `docs/notes/09-real-rag-and-manual-runbook.md`.",
        "",
        "## Notes",
        "",
        f"- Threshold `{payload['dup_sim_threshold']}` was tuned on **this same 16-case set** "
        "(not a held-out split). Production must pick the cutoff on separate data.",
        "- Full per-case JSON is local-only: `backend/tests/evals/results/real/retrieval_hit_at_3.json` (gitignored).",
        "- CI stays on mock paraphrase hit@3; this summary is informational only.",
        "",
    ]
    SUMMARY_FILE.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_FILE.write_text("\n".join(lines), encoding="utf-8")


async def main_async() -> int:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    counts = fixture_type_counts(RETRIEVAL_FIXTURES)
    print(
        f"Fixtures: {len(RETRIEVAL_FIXTURES)} cases ({counts})",
        flush=True,
    )

    try:
        report = await evaluate_real(RETRIEVAL_FIXTURES, k=3)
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
        "metric": "hit@1 + hit@3 + MRR + false_positive_rate",
        **report,
        "note": (
            "CI uses mock embeddings via pytest tests/evals/test_retrieval.py "
            "(paraphrase hit@3 only). This file is the local real-embedding report."
        ),
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    _write_summary(payload)
    _print_misranks(payload.get("misranks") or [])

    # Compact console summary (not the full JSON dump)
    print("\n=== Summary ===", flush=True)
    print(
        f"hit@1={payload['hit_rate_at_1']}  hit@3={payload['hit_rate_at_3']}  "
        f"MRR={payload['mrr']}  FP={payload['false_positive_rate']}",
        flush=True,
    )
    for ctype in ("paraphrase", "cross_lingual", "same_domain_negative"):
        b = payload["by_case_type"].get(ctype, {})
        print(
            f"  {ctype}: hit@1={b.get('hit_rate_at_1')} hit@3={b.get('hit_rate_at_3')} "
            f"MRR={b.get('mrr')} FP={b.get('false_positive_rate')}",
            flush=True,
        )
    print(f"\nWrote {OUT_FILE}", flush=True)
    print(f"Wrote {SUMMARY_FILE}", flush=True)
    return 0


def main() -> None:
    raise SystemExit(asyncio.run(main_async()))


if __name__ == "__main__":
    main()
