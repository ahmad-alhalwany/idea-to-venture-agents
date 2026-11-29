# Step 7 — App connects as app_user (not superuser)

## What we built
- Two DB roles:
  - **`migrator`**: owns tables; `BYPASSRLS` for maintenance only; used by Alembic (`DATABASE_URL_MIGRATIONS`) and checkpointer DDL.
  - **`app_user`**: `LOGIN`, `NOSUPERUSER`, `NOBYPASSRLS`, **not** table owner; least-privilege GRANTs; used by the API (`DATABASE_URL`).
- Removed `SET LOCAL ROLE` from `get_db_session` — runtime already *is* `app_user`, so RLS policies apply without role switching.
- Alembic `0005_separates_migrator_app_user`: create/harden roles (when connected as bootstrap superuser), `ALTER … OWNER TO migrator`, re-assert grants.
- Init `01_extensions_and_roles.sql` creates both roles on fresh volumes.
- Tests: `test_app_db_role.py` asserts `rolsuper=false`, `rolbypassrls=false`, and `ALTER TABLE audit_logs DISABLE TRIGGER` fails for the app connection.

## Why
Priority #2: connecting as table-owner/superuser made RLS a paper tiger (`BYPASSRLS`). Separating DDL owner from runtime role is standard German/enterprise Postgres hygiene.

## Why we dropped `SET LOCAL ROLE`
It existed only because `DATABASE_URL` used the bootstrap owner. After the app logs in as `app_user` directly, `SET ROLE` adds complexity and a privilege-escalation foot-gun (`GRANT app_user TO …`). Session vars (`app.current_user_id` / `role`) remain.

## Why `migrator` keeps `BYPASSRLS`
Tables use `FORCE ROW LEVEL SECURITY`, so even the owner cannot skip policies without bypass. Maintenance seeds/cleanup/Alembic data fixes need it. The **application never** receives this role.

## Files changed
- `backend/db/init/01_extensions_and_roles.sql`
- `backend/alembic/versions/0005_separates_migrator_app_user.py`
- `backend/alembic/sql/0000_initial_schema.sql` / `env.py`
- `backend/app/core/config.py` — `database_url_migrations`
- `backend/app/db/session.py` — no SET ROLE; `migrations_engine`
- `backend/app/main.py` — checkpointer setup via migrator, runtime pool via app_user
- `.env` / `.env.example`
- `backend/tests/test_app_db_role.py`, `test_permissions_rls.py`
- `docs/notes/07-app-user-not-superuser.md`

## Verify
```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic current
# → 0005_separates_migrator_app_user (head)

.\.venv\Scripts\python.exe -m pytest tests/test_sod.py tests/test_permissions_rls.py tests/test_app_db_role.py -q --tb=short

docker compose exec postgres psql -U appuser -d idea_venture_db -c "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname IN ('app_user','migrator');"
```

## Interview Q&A
**Q1: Why two connection strings?**  
A: Least privilege. The web process never holds a role that can `CREATE TABLE`, own audit triggers, or bypass RLS. Migrations run out-of-band (startup job / CI) as `migrator`.

**Q2: If FORCE RLS blocks the owner, how do migrations work?**  
A: `migrator` is explicitly `BYPASSRLS` for DDL/maintenance only. `app_user` stays `NOBYPASSRLS`, so production traffic cannot disable triggers or read other tenants’ rows.
