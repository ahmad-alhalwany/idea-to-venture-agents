# 23 — Public live demo (recruiter-ready)

Branch: `feat/public-demo` — do not push/deploy without approval.

## What recruiters see
1. Landing (`/`) — pitch, demo video, Try it, architecture, privacy + Impressum
2. Examples (`/examples`) — guest cookie, pre-seeded `is_example` ideas, 0 LLM
3. Run your own — caps (2/day guest+IP, global day cap), Turnstile (when configured),
   guardrail on input, HITL with demo SoD relax for guests
4. Under the hood — LLM timeline + guardrail events + Verify audit log
5. Evidence — sourced facts vs model estimates

## Ops
- `DEMO_RUNS_ENABLED` kill switch → examples-only UI
- Guest purge every 6h (`expires_at` = 7 days)
- `docker-compose.demo.yml` mem limits; no Ollama/Langfuse/pgAdmin
- `deploy/Caddyfile.snippet` + `deploy/guardrail-mock`

## Seed
```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.seed_demo_users
.\.venv\Scripts\python.exe -m scripts.seed_example_runs
```

## Tests
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_demo_limits.py tests/test_guardrail_client.py tests/test_guest_isolation_rls.py tests/test_audit_verify_endpoint.py -q
```

## Guardrail hosting
- ONNX = **Hugging Face Docker Space** (see note **24**). CX23 never loads weights.
- Compose: `docker-compose.demo.yml` (remote URL) + optional `docker-compose.demo.local-guardrail.yml` (mock).

## Skipped / deferred
- Push / Hetzner deploy (requires your go-ahead)
- Embedding Turnstile widget JS (API verifies when secret set; site key exposed via `/demo/status`)
