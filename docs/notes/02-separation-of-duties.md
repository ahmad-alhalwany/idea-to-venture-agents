# Step 2 — Separation of duties

## What we built
- API: every `*-decide` endpoint calls `assert_not_idea_owner(idea, current_user)` after loading the idea → **403** if `idea.owner_id == user.id`.
- Role gate remains: only `reviewer` / `admin` may call decide endpoints.
- DB: RLS `approvals_insert` WITH CHECK now also requires the deciding user is **not** the idea owner (`NOT EXISTS` on `ideas.owner_id`).
- Alembic revision `0002_approvals_sod`.
- UI: decision buttons only when `canDecide` = (reviewer|admin) **and** `user.id !== idea.owner_id`; otherwise a SoD message is shown.

## Why
Priority #2 (Permissions) + enterprise HITL: self-approval defeats the human gate. Enforcing SoD in **both** FastAPI and Postgres RLS means a forged client or a bug in one layer still cannot write an approval for one’s own idea.

## Files changed
- `backend/app/core/deps.py` — `assert_not_idea_owner`
- `backend/app/routers/runs.py` — all five decide handlers
- `backend/alembic/versions/0002_approvals_sod_insert.py`
- `backend/db/init/02_schema_and_rls.sql` — bootstrap policy aligned
- `frontend/app/ideas/[id]/page.tsx` — `canDecide`
- `backend/tests/test_sod.py`
- `docs/notes/02-separation-of-duties.md`

## Interview Q&A
**Q1: Why enforce SoD in the database and not only in the API?**  
A: Defense in depth. API checks are the UX-friendly first line; RLS WITH CHECK is the hard guarantee that even a compromised app path or raw SQL as `app_user` cannot insert an approval for an idea the actor owns.

**Q2: Can an admin approve their own idea?**  
A: No. SoD applies to both reviewer and admin when they are the `owner_id`. Another admin/reviewer must decide.
