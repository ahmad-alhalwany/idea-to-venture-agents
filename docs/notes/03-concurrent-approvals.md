# Step 3 — Concurrent approvals

## What we built
- Transitional `StageRunStatus.DECIDING` ("deciding"): first reviewer to call `*-decide` **claims** the `stage_runs` row with `SELECT … FOR UPDATE`, then sets status to `deciding`.
- Second concurrent request sees status ≠ `running` → **HTTP 409**.
- DB hard guarantee: `UNIQUE INDEX uq_approvals_stage_run_id` on `approvals(stage_run_id)` — a double insert races into `IntegrityError` → still **409**.
- Helper `_add_approval_exclusive` wraps the insert + flush and maps integrity failure to 409.
- Wired on **all five** decide endpoints: intake, evaluation, market, business-case, critic.
- If graph `ainvoke` fails after a successful claim → stage_run marked `failed` (Retry UI path).
- Alembic revision `0003_concurrent_approvals` (CHECK includes `deciding` + unique index). Init SQL aligned for fresh Docker volumes.

## Why
Priority #1 (Human approval) + #4 (Operations): two reviewers hitting Approve at the same moment must not open the next pipeline stage twice or leave two approval rows for one stage_run. Claim + UNIQUE is defense in depth (app lock + DB constraint).

## Files changed
- `backend/app/db/models.py` — `DECIDING`, `UniqueConstraint` on Approval
- `backend/app/routers/runs.py` — `_claim_stage_run_for_decision`, `_add_approval_exclusive`, all decide handlers
- `backend/alembic/versions/0003_concurrent_approvals.py`
- `backend/db/init/02_schema_and_rls.sql`
- `docs/notes/03-concurrent-approvals.md`

## Verify
```powershell
# 1) Migration applied
cd backend
.\.venv\Scripts\python.exe -m alembic current
# expect: 0003_concurrent_approvals

# 2) Constraint + index in Postgres
docker compose exec postgres psql -U appuser -d idea_venture_db -c "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'stage_runs'::regclass AND contype = 'c';"
docker compose exec postgres psql -U appuser -d idea_venture_db -c "SELECT indexname FROM pg_indexes WHERE tablename = 'approvals' AND indexname LIKE '%stage_run%';"

# 3) Manual race (two reviewers, same idea awaiting approval):
#    Reviewer A POST /ideas/{id}/decide  → 200
#    Reviewer B POST /ideas/{id}/decide  → 409
```

## Interview Q&A
**Q1: Why `FOR UPDATE` and a UNIQUE index — isn't one enough?**  
A: `FOR UPDATE` serializes claims inside the decide transaction so the second reviewer fails fast with a clear 409 before we resume LangGraph. The UNIQUE index is the last line of defense if two transactions still race past the claim (e.g. different stage_run lookup paths) — Postgres refuses a second approval row.

**Q2: What happens if the graph crashes after claim but before Approval insert?**  
A: We catch the exception, mark the stage_run `failed`, and re-raise. The UI Retry path can start a fresh run; we do not leave the idea stuck forever in `deciding` without an error signal.
