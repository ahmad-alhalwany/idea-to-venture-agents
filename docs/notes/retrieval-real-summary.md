# Retrieval real-eval summary (Ollama)

- **created_at:** `2026-11-29T15:49:25.279700+00:00`
- **mode / model:** `ollama_real` / `nomic-embed-text` @ 768d
- **total cases:** 16 (paraphrase 6 · cross_lingual 5 · same_domain_negative 5)

## Overall (positive cases = paraphrase + cross_lingual)

| Metric | Value |
|---|---|
| hit@1 | **0.8182** (9/11) |
| hit@3 | **1.0** (11/11) |
| MRR | **0.9091** |
| false_positive_rate | **0.125** (2/16) |
| dup_sim_threshold | 0.72 |

## By case type

| Type | n | hit@1 | hit@3 | MRR | FP rate |
|---|---|---|---|---|---|
| paraphrase | 6 | 0.8333 | 1.0 | 0.9167 | 0.1667 |
| cross_lingual | 5 | 0.8 | 1.0 | 0.9 | 0.2 |
| same_domain_negative | 5 | — | — | — | 0.0 |

## Misranks (wrong above correct)

- **q-invoice** (paraphrase): wrong `inv-noise-contract` sim=0.04 > correct `inv-2` sim=0.0244
- **q-shift-de** (cross_lingual): wrong `shift-de-noise` sim=0.6179 > correct `shift-en-2` sim=0.4879

## Notes

- Threshold `0.72` was tuned on **this same 16-case set** (not a held-out split). Production must pick the cutoff on separate data.
- Full per-case JSON is local-only: `backend/tests/evals/results/real/retrieval_hit_at_3.json` (gitignored).
- CI stays on mock paraphrase hit@3; this summary is informational only.
