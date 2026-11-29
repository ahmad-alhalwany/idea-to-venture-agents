# Step 1 — Eval regression gate

## What we built
- Metrics aggregator that groups eval pytest outcomes **per agent** into:
  - `schema_pass_rate` (structure / ranges — runs on mock)
  - `quality_pass_rate` (strong/weak score expectations — real LLM)
  - `ordering_pass_rate` (strong > weak — real LLM)
- Archive files under `tests/evals/results/` now include a `metrics` block.
- Committed **mock baseline**: `tests/evals/baselines/mock_baseline.json`
- CLI:
  - `python -m tests.evals.compare_baseline` → fails (exit 1) on regression beyond thresholds
  - `python -m tests.evals.update_baseline` → promote latest archive to baseline (intentional change)
- CI (`evals.yml`):
  - Job `evals-mock` always runs **mock LLM** + regression vs `mock_baseline.json`
  - Optional job `evals-groq` for real Groq when `workflow_dispatch` or `vars.RUN_GROQ_EVALS=true` + `secrets.GROQ_API_KEY`

## Why
Priority #3 (LLM quality): without a baseline gate, a prompt change can silently weaken schema or quality while CI still “looks green” if you only glance at raw pytest. Comparing metrics to a frozen baseline makes regressions explicit.

## Thresholds
| Metric | Max allowed drop |
|---|---|
| `schema_pass_rate` | **0.0** (any drop fails) |
| `quality_pass_rate` | **0.10** (10 percentage points — LLM noise) |
| `ordering_pass_rate` | **0.0** |

Null metrics (e.g. quality on mock runs) are **not** compared.

## Mock vs real LLM in CI
- **Default CI = mock.** No API keys in the mock job. Schema tests execute via `call_llm_mock`; quality/ordering are `skipped`.
- **Real Groq:** add repo secret `GROQ_API_KEY`, set Actions variable `RUN_GROQ_EVALS=true` (or run workflow manually), then optionally commit `real_baseline.json` via `update_baseline --name real_baseline.json`.

## Files changed
- `backend/tests/evals/metrics.py` — aggregate + compare
- `backend/tests/evals/compare_baseline.py` — regression CLI
- `backend/tests/evals/update_baseline.py` — baseline update CLI
- `backend/tests/evals/conftest.py` — write `metrics` into archives
- `backend/tests/evals/baselines/mock_baseline.json` (+ source copy)
- `backend/tests/test_eval_metrics.py` — unit tests
- `.github/workflows/evals.yml` — mock gate + optional Groq job
- `docs/notes/01-eval-regression-gate.md` — this note

## Interview Q&A
**Q1: How do you stop a prompt change from silently hurting quality?**  
A: Fixed eval fixtures + archived metrics keyed by prompt hash, compared to a committed baseline in CI. Schema regressions fail immediately (0 drop); quality allows a small threshold for model noise; intentional improvements update the baseline with an explicit command.

**Q2: Why separate mock and real LLM jobs?**  
A: Mock keeps the PR gate fast, free, and deterministic for schema contracts. Real Groq validates score ranges and strong>weak ordering but needs a secret, costs quota, and is noisier — so it is optional behind `GROQ_API_KEY` / `RUN_GROQ_EVALS`.
