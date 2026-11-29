# 11 — Owner Intake Clarifications (+ bugfixes)

## Why
When Intake returns `needs_clarification`, the **owner** (not the reviewer) answers
the gaps. Reviewer still owns the approval gate (HITL / SoD).

## Design
- Field: `owner_answers` (separate from `reviewer_feedback`)
- Max **2** answer rounds; then escalate with note **still incomplete**
- Each submit → `audit_logs` event `intake_owner_answers` (IDs + round/count only)

## API
- `POST /ideas/{id}/intake-clarifications` `{ "answers": ["...", "..."] }` — owner only
- `GET /ideas/{id}/intake-stream` inherits `owner_answers` + `clarification_round` from last intake run
- SSE `awaiting_approval` includes `clarification_round`

## Migration
- `0009_audit_intake_owner_answers` — extends `audit_logs.event_type` CHECK

## Manual-test bugfixes (2026-11-29)

### Bug 1 — Tokens = 0 / cost = €0 on successful Groq
**Cause:** `call_llm_structured` used `with_structured_output()` without `include_raw=True`,
so the parsed Pydantic model discarded Groq `usage` (`prompt_tokens` / `completion_tokens`).
`LLMCallLog` always defaulted tokens/cost to 0.

**Fix:** `include_raw=True` → `extract_token_usage()` from `usage_metadata` or
`response_metadata.token_usage`; `estimate_cost_eur()` from `app/llm/pricing.py` table.
UI labels cost as **estimated**.

### Bug 2 — Idea had 3 calls, UI table showed 2
**Cause:** Backend had all 3 rows (mock run1 + groq run2 + groq run3 on their
`stage_run_id`s, including `status=edited`). Aggregation via `stage_runs` was correct.
`refetchInterval` for costs stopped the moment `isStreaming` became `false`, often
*before* a final refetch after `_save_llm_call_log` committed.

**Fix:** `useEffect` invalidates `idea-costs` + `idea-pipeline` when any stream
reaches `awaiting_approval` / `completed`; owner clarification submit also invalidates costs.

### Bug 3 — UI stuck on "round 1/2" after first answers
**Cause:** Counter came only from `pipeline.clarification_round`. After re-run, a new
`StageRun` starts with empty `agent_output` → pipeline briefly/stale read as `0`
→ UI shows `0+1 = round 1/2`. SSE did not send the round either.

**Fix:** Persist/inherit round on stream; SSE emits `clarification_round`; pipeline uses
`max_clarification_round()` across all intake runs; UI takes
`max(streamRound, pipelineRound)`.

## Test
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_intake_clarifications.py tests/test_llm_pricing.py tests/test_costs_all_stage_runs.py -q
```
