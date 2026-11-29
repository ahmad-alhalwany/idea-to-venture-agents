# Retrieval real-eval summary (Ollama)

- **created_at:** `2026-11-29T16:18:20.873006+00:00` (after mock/real fix)
- **mode / model:** `ollama_real` / `nomic-embed-text` @ 768d
- **total cases:** 16 (cross_lingual 5 · paraphrase 6 · same_domain_negative 5)

## Before vs after (same 16 fixtures)

| Metric | Before (contaminated) | After (fix) |
|---|---|---|
| hit@1 | 0.8182 (9/11) | **0.8182** (9/11) |
| hit@3 | 1.0 (11/11) | **1.0** (11/11) |
| MRR | 0.9091 | **0.9091** |
| false_positive_rate | 0.125 (2/16) | **0.125** (2/16) |
| paraphrase hit@1 / FP | 0.8333 / **0.1667** | **1.0 / 0.0** |
| cross_lingual hit@1 / FP | 0.8 / 0.2 | 0.6 / 0.4 |
| same_domain_negative FP | 0.0 | **0.0** |
| q-invoice top sims | **~0.02–0.04** (broken) | **~0.85–0.93** (healthy) |

Overall hit@1 stayed ~0.82 because two **real** cross-lingual misranks remain (DE same-domain noise outranks EN paraphrase). The important fix: paraphrase FP dropped **0.17 → 0.0** and invoice left the mock↔real fingerprint band.

## By case type (after)

| Type | n | hit@1 | hit@3 | MRR | FP rate |
|---|---|---|---|---|---|
| paraphrase | 6 | 1.0 | 1.0 | 1.0 | 0.0 |
| cross_lingual | 5 | 0.6 | 1.0 | 0.8 | 0.4 |
| same_domain_negative | 5 | — | — | — | 0.0 |

## Misranks after fix (wrong above correct)

- **q-solar-de** (cross_lingual): wrong `solar-de-noise` sim=0.5873 > correct `solar-en-1` sim=0.5362
- **q-shift-de** (cross_lingual): wrong `shift-de-noise` sim=0.6179 > correct `shift-en-2` sim=0.4879

## Root cause (q-invoice ~0.04)

Cosine **0.02–0.04** is the fingerprint of comparing a **mock** vector with a **nomic** vector (verified: `cos(real, mock)≈0.02–0.04`, while `cos(real, real)≈0.85+` for the same invoice paraphrase).

Contributing factors:
1. No `embedding_model` column → DB rows could be mock or nomic with no provenance (startup KB seed defaulted to `force_mock=True`).
2. Embed client used legacy `/api/embeddings` without retries / mock-fingerprint guard; real eval could not prove every vector was nomic.
3. Prefixes (`search_query:` / `search_document:`), L2-normalization, and cosine (dot of unit vectors / pgvector `1 - <=>`) were already correct — the bug was **space mixing**, not the similarity formula.

Fixes: Alembic `0007_embedding_model`, prefer Ollama `/api/embed`, reject mock fingerprint in real mode, reembed all rows to `nomic-embed-text` (12 ideas + 3 kb_chunks verified).

## Notes

- Threshold `0.72` was tuned on **this same 16-case set** (not a held-out split). Production must pick the cutoff on separate data.
- Full per-case JSON is local-only: `backend/tests/evals/results/real/retrieval_hit_at_3.json` (gitignored).
- CI stays on mock paraphrase hit@3; this summary is informational only.
