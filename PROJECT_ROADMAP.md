# Idea-to-Venture Agent Pipeline — Roadmap

## 1. Vision
A multi-agent system that takes an employee's idea through
**Intake → Evaluation → Market Analysis → Business Case → Venture-ready**,
with a human approval gate (approve / edit / reject) between every stage.

Priorities (every phase serves at least one):
1. Human approval  2. Permissions  3. LLM quality (evals)  4. Operations (monitoring, cost, failures)

## 2. Agents
1. **Intake Agent** — receives the idea, asks clarifying questions if something is missing.
2. **Evaluator Agent** — scores the idea on fixed criteria (feasibility, innovation, risk) with reasoning.
3. **Market Agent** — searches the web for competitors and market size, always cites sources.
4. **Business Case Agent** — rough estimate of costs and revenue.
5. **Critic Agent** — reviews the other agents' output and lists weaknesses.

## 3. Phases

### Phase 0 — Foundation (DONE)
Docker Compose (Postgres + pgvector, Redis, pgAdmin), DB roles (`app_user`, `agent_role`, `readonly_role`), RLS, immutable audit log with hash chain, `models.py`.

### Phase 1 — Adapt schema + fixes + API core
- **Schema:** `users`, `ideas`, `stage_runs` (one row per agent run per stage), `approvals` (decision, comment, decided_by, decided_at), `llm_calls` (provider, model, tokens_in, tokens_out, cost_eur, latency_ms, status), `audit_logs`.
- `idea_stage` ENUM: `intake`, `evaluation`, `market`, `business_case`, `venture_ready`, `rejected`.
- **RLS:** owner sees only own ideas; reviewer/admin see all. Every write policy has `WITH CHECK`.
- **Known fixes from the review of Phase 0:**
  - Use `NULLIF(current_setting('app.current_user_id', true), '')::uuid` (empty string after connection reuse).
  - `ALTER TABLE ... FORCE ROW LEVEL SECURITY`; app roles must not own tables, no `SUPERUSER` / `BYPASSRLS`.
  - Audit log: `REVOKE UPDATE, DELETE, TRUNCATE` from app roles + `BEFORE TRUNCATE` statement trigger.
  - Hash chain: `pg_advisory_xact_lock(...)` in the trigger to avoid forks under concurrent inserts.
  - No personal data (names, emails, idea text) inside `audit_logs.event_data` — IDs only (GDPR right to erasure).
  - Decide one source of truth for schema: move tables/RLS/triggers into **Alembic** migrations; keep only extensions + roles in `initdb`. ✅ (`0000_initial_schema` + slim `02_schema` no-op; see `docs/notes/05-alembic-schema-source-of-truth.md`.)
  - App must not connect as superuser: `migrator` (DDL) vs `app_user` (runtime, NOBYPASSRLS). ✅ (`docs/notes/07-app-user-not-superuser.md`)
  - Bind Postgres port to `127.0.0.1`; secrets from `.env`.
- **FastAPI:** `config.py` (Pydantic Settings), async DB session that sets context with `set_config(..., true)` + bind params in an `after_begin` event (never f-strings), simple JWT auth with roles.

### Phase 2 — Vertical slice: ONE agent + ONE approval gate
- Evaluator Agent with Pydantic structured output.
- LangGraph graph with **PostgresSaver** checkpointer and `interrupt()` for approve / edit / reject.
- Endpoints: submit idea, get idea + current stage, approve / edit / reject.
- Every decision written to `approvals` and `audit_logs`.
- **Done when:** I submit an idea, see the evaluation, approve it, and see the audit entry — and an owner cannot see another owner's idea.

### Phase 3 — Evals (before adding more agents)
- ~10 fixed test ideas (strong, weak, vague, off-topic, duplicate) in a fixtures file.
- pytest checks: valid schema, scores in range, expected ordering (strong > weak), vague ideas flagged, no crashes.
- Save results per prompt version to compare runs; run in GitHub Actions on every change to prompts/models.

### Phase 4 — Operations
- LLM wrapper: timeouts, retries with backoff, **provider fallback** (e.g. Groq → Gemini → Ollama).
- Every call logged to `llm_calls` → tokens and € cost per idea and per stage.
- **Langfuse** (self-hosted) tracing for each agent step.
- Health endpoint + clear error states for an idea when a stage fails.

### Phase 5 — Remaining agents
Intake (clarifying questions loop), Market (web search with citations), Business Case, Critic.
Approval gate between every stage; "edit" sends feedback back to the same agent. Extend the eval suite for each new agent.

### Phase 6 — Frontend
Next.js: idea list (filtered by role), stage timeline, approval screen (approve / edit / reject), cost per idea, live progress via SSE.

### Later (only if time allows)
Keycloak, Temporal, Kubernetes + Helm, Elasticsearch, ArgoCD, Prometheus/Grafana.
