# Step 6 — Redis rate limiting on `/auth/login`

## What we built
- Shared Redis client on `app.state.redis` (created in FastAPI lifespan, closed on shutdown).
- `enforce_login_rate_limit()` — fixed-window counters via `INCR` + `EXPIRE`:
  - per **IP**: default 10 / 60s (`LOGIN_RATE_LIMIT_IP`)
  - per **username/email**: default 5 / 60s (`LOGIN_RATE_LIMIT_USER`)
- Wired into `POST /auth/login` **before** password verify (avoids bcrypt burn under spray).
- Exceeded → **HTTP 429** + `Retry-After`.
- Redis errors: **fail-open** in development, **fail-closed (503)** when `environment=production` (or explicit flag).
- Tests: threshold → 429; fail-open / fail-closed paths.

## Why
Priority #4 (Operations) + auth security: unrestricted login is a free bcrypt/CPU and credential-stuffing surface. Redis is already in Docker Compose for ops — reuse it instead of paying for a SaaS WAF locally.

## Files changed
- `backend/app/core/rate_limit.py`
- `backend/app/core/config.py` — limit settings
- `backend/app/main.py` — attach/close Redis
- `backend/app/routers/auth.py` — call before credential check
- `backend/tests/test_login_rate_limit.py`
- `docs/notes/06-redis-login-rate-limit.md`

## Verify
```powershell
# Redis up
docker compose ps redis

cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_login_rate_limit.py -q --tb=short

# Manual (after restarting API): 6th attempt with same email in <60s → 429
# curl -X POST http://127.0.0.1:8000/auth/login -d "username=x@y.z&password=bad"
```

Optional env overrides in `.env`:
```
LOGIN_RATE_LIMIT_IP=10
LOGIN_RATE_LIMIT_USER=5
LOGIN_RATE_LIMIT_WINDOW_SECONDS=60
```

## Interview Q&A
**Q1: Why rate-limit before verifying the password?**  
A: `bcrypt` is intentionally slow. Under a spray attack, checking Redis counters first drops most requests cheaply and protects CPU/latency for real users.

**Q2: Fail-open vs fail-closed if Redis is down?**  
A: Dev fail-open keeps the app usable when Redis is flaky locally. Production fail-closed prefers denying login over exposing an unlimited brute-force window — availability vs security trade-off made explicit by environment.
