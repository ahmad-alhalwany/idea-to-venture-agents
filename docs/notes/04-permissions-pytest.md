# Step 4 — Pytest permissions (RLS + SoD)

## What we built
- Integration tests (`tests/test_permissions_rls.py`) against live Postgres:
  1. Owner **cannot** `SELECT` another owner's idea
  2. Owner **can** see their own idea
  3. Reviewer **sees both** ideas
  4. Owner cannot `INSERT` into `approvals` for their own idea (RLS SoD), even if session role claims `reviewer`
- Unit tests extended: admin who owns an idea is also blocked by `assert_not_idea_owner`
- **Production fix required for honesty:** `get_db_session` now runs `SET LOCAL ROLE app_user` so policies actually apply (previously `DATABASE_URL` used table-owner/`BYPASSRLS` and RLS was a no-op).
- Alembic `0004_rls_app_user_stage_runs`: `GRANT` + insert/update policies so `app_user` can still write `stage_runs` after the role switch.

## Why
Priority #2 (Permissions): without automated tests, RLS/SoD are claims. The SET ROLE fix closes the gap where policies looked correct in SQL but never ran for the app connection.

## Files changed
- `backend/app/db/session.py` — `SET LOCAL ROLE app_user`
- `backend/alembic/versions/0004_rls_app_user_stage_runs.py`
- `backend/db/init/02_schema_and_rls.sql` — bootstrap aligned
- `backend/tests/test_permissions_rls.py`
- `backend/tests/test_sod.py`
- `docs/notes/04-permissions-pytest.md`

## Verify
```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
# → 0004_rls_app_user_stage_runs

.\.venv\Scripts\python.exe -m pytest tests/test_sod.py tests/test_permissions_rls.py -q --tb=short
```

## Interview Q&A
**Q1: Why `SET LOCAL ROLE app_user` if the connection already has the data?**  
A: Table owners / superusers often have `BYPASSRLS`. Session variables alone do nothing then. Switching to `app_user` (with `FORCE ROW LEVEL SECURITY`) makes the policies the real enforcement layer.

**Q2: How do you test that an owner cannot approve their own idea at the DB layer?**  
A: Seed a `stage_run`, open `get_db_session` as that owner (even with role=`reviewer`), try `INSERT` into `approvals`, expect a policy / RLS violation — independent of the FastAPI SoD helper.
