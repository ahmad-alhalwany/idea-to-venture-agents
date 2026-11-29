# Step 5 — Alembic as schema source of truth

## What we built
- New baseline revision `0000_initial_schema` loads `alembic/sql/0000_initial_schema.sql`: tables, RLS (+ FORCE), grants, SoD/owner policies, `deciding` status, stage_runs write policies for `app_user`, immutable audit triggers/hash chain.
- Migration chain: `0000` → `0001` → `0002` → `0003` → `0004` (incremental history preserved; idempotent where they re-apply policies).
- Docker `initdb` slimmed: `02_schema_and_rls.sql` is a **no-op** notice. Kept: `01_extensions_and_roles.sql` + `03_langfuse_db.sql`.
- Fresh volume path: Postgres starts → roles/extensions → API lifespan → `alembic upgrade head` creates schema.

## Why
Priority #2 + #4: one source of truth for schema avoids drift between init SQL and later Alembic patches. Interview signal: “we don’t bootstrap tables twice; migrations own DDL.”

## Files changed
- `backend/alembic/versions/0000_initial_schema.py`
- `backend/alembic/sql/0000_initial_schema.sql`
- `backend/alembic/versions/0001_approvals_owner_select.py` — `down_revision = 0000_initial_schema`
- `backend/db/init/02_schema_and_rls.sql` — no-op
- `backend/db/init/01_extensions_and_roles.sql` — comment clarifying scope
- `docs/notes/05-alembic-schema-source-of-truth.md`

## Verify
```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic history
# expect: 0000_initial_schema -> … -> 0004_rls_app_user_stage_runs (head)

.\.venv\Scripts\python.exe -m alembic current
# existing DB already at 0004 stays at head (0000 is ancestor, not re-run)

.\.venv\Scripts\python.exe -m pytest tests/test_sod.py tests/test_permissions_rls.py -q --tb=short
```

Fresh-volume mental model (do **not** wipe prod data casually):
1. `docker compose down -v` (destroys DB volume)
2. `docker compose up -d postgres`
3. Start API → migrations create schema from `0000`…`head`

## Interview Q&A
**Q1: Why keep incremental 0001–0004 if 0000 already has the final policies?**  
A: Existing environments are stamped at later revisions; rewriting history would force messy re-stamps. 0000 is for empty DBs; 0001–0004 remain the path already applied in running volumes and document why each policy changed.

**Q2: What still belongs in Docker initdb?**  
A: Only things Postgres must have before the app can migrate safely: extensions (`pgcrypto`, `vector`) and login roles (`app_user`, `agent_role`, …). Application tables and RLS belong in Alembic.
