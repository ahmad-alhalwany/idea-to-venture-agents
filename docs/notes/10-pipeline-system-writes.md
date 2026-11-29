# Step 10 — Pipeline system writes (SECURITY DEFINER)

## Bug (manual UI)
Owner created an idea → **Start Intake Check** →  
`UPDATE statement on table 'ideas' expected to update 1 row(s); 0 were matched`  
No LLM call was logged.

## Confirmed cause (logs + policies)
1. Intake SSE (`runs.py`) does `idea.langgraph_thread_id = …` inside `get_db_session(owner)`.
2. SQL log: `UPDATE ideas SET langgraph_thread_id=… WHERE id=…` then **ROLLBACK**.
3. RLS on `ideas`: **SELECT + INSERT only** for `app_user` — **no UPDATE policy**.
4. After step 7, `app_user` is **NOBYPASSRLS**, so the UPDATE matches **0 rows** → SQLAlchemy raises.

Giving the owner a general `UPDATE` policy would let them set `current_stage = venture_ready` and skip human gates — rejected.

## Fix choice: SECURITY DEFINER (not agent_role SET ROLE)

| Option | Why / why not |
|---|---|
| **SECURITY DEFINER functions** (chosen) | Migrator-owned; encode SoD in SQL (`reviewer/admin` advance stage; owner may bind thread / set own embedding); `REVOKE UPDATE ON ideas FROM app_user` so ORM/raw UPDATE cannot bypass. |
| `SET LOCAL ROLE agent_role` | `agent_role` historically had broad `USING (true)` on stage_runs; elevating app connections to a write-all role is a wider blast radius and still needs per-action checks. |

Functions (Alembic `0008`):
- `pipeline_bind_thread` — owner of idea **or** reviewer/admin
- `pipeline_advance_stage` — **reviewer/admin only** + optimistic `from_stage`
- `pipeline_set_embedding` — idea owner (or admin)

Python wrappers: `app/db/pipeline_ops.py`. Streams/decides call these instead of dirtying `Idea` ORM fields.

## Why existing tests missed it
1. **Permissions tests** seed/cleanup via **migrator (BYPASSRLS)** and assert SELECT/SoD INSERT — they never ran owner `UPDATE ideas`.
2. **RAG RLS tests** use `force_mock` embed under migrator or only exercise SELECT filters.
3. **Eval / unit tests** do not hit Intake SSE or `langgraph_thread_id` persistence.
4. **No e2e** for “owner starts Intake → DB write succeeds” after removing BYPASSRLS.
5. Gap: table `GRANT UPDATE` existed while RLS denied UPDATE — looked “granted” in grants tests if any, but runtime still failed; we now **REVOKE UPDATE** and route writes through DEFINER.

## Verify
```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest tests/test_pipeline_system_writes.py tests/test_rag_rls.py tests/test_permissions_rls.py -q --tb=short
```

## Interview line
> "After we removed BYPASSRLS, owner Intake failed because ideas had no UPDATE policy; instead of granting owners UPDATE (gate bypass), I moved pipeline mutations into migrator-owned SECURITY DEFINER functions with SoD checks and added an e2e test that owners cannot raw-update current_stage."
