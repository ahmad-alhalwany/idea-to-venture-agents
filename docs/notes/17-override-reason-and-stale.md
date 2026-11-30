# 17 — Override reason + stale stages after send-back

## Why
1. **Override (Priority #1 Human approval):** if Critic says `revise`/`kill` (or
   another stage has a negative reco) and the reviewer still **Approves**, the
   reason must be explicit — stored on `approvals.edit_payload` with
   `override: true`.
2. **Stale (Priority #1 + honest UI):** after Send back to an earlier stage,
   downstream outputs (e.g. Critic) must not look current. They are marked
   `stale`, hidden from pipeline panels, and re-created when the pipeline
   reaches that stage again.

## Override behaviour
- Helper: `app/agents/override.py` — negative recos per stage
- Gate: `_require_override_comment` on decide endpoints (evaluation / market /
  business_case / critic)
- Approve + negative reco + empty comment → HTTP 400
- Success → `edit_payload = { override, agent_recommendation, reason }`
- Audit meta: `{ override: true }` (no free-text)
- UI (Critic): Approve disabled until comment; label becomes **Override → Venture Ready**

## Migration
- `0011_stage_run_stale_sent_back`: CHECK allows `sent_back` + `stale` on
  `stage_runs.status`, and `send_back` on `approvals.decision`

## Stale behaviour
- `StageRunStatus.STALE` + `stages_after(target)` in `send_back.py`
- On Critic `send_back`: `_mark_downstream_stale` flips later runs to `stale`
- `GET /ideas/{id}/pipeline`:
  - skips `stale` / `sent_back` / `failed` / `rejected` in `_pick`
  - returns `stale_stages: string[]`
- UI: banner + hide panels for stale stages; reset downstream stream memory on send-back
- Re-run: target stage stream starts with feedback; later stages get a **new**
  StageRun when the pipeline advances to them again

## Tests
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_override.py tests/test_send_back.py tests/test_stale_on_send_back.py -q
```

## Interview line
> "If a reviewer overrides Critic's revise/kill with Approve, the API requires a written reason stored on the approval row; and after send-back we mark downstream StageRuns stale so the UI never shows outdated Critic output until that stage is re-run."
