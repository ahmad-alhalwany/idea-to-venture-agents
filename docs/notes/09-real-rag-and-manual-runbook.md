# Step 9 — Real RAG locally + manual UI runbook

## What we did
1. Hardened `.gitignore` (`.env`, secrets, `__pycache__`, `node_modules`, venv, docker volume dirs, eval result JSON).
2. Installed/used **Ollama** + pulled **`nomic-embed-text`**.
3. One-shot re-embed: `python -m app.rag.reembed` (ideas + KB with real vectors, L2-normalized, nomic task prefixes).
4. Real retrieval report (separate from mock CI):
   - `backend/tests/evals/results/real/retrieval_hit_at_3.json`
   - **hit_rate@3 = 1.0** (2/2 fixture clusters; `mode=ollama_real`)
5. Seeded demo users for UI walkthrough.
6. Documented Groq + UI path Intake → venture_ready.

## Real retrieval result (summary)
| Metric | Value |
|---|---|
| Model | `nomic-embed-text` @ 768d |
| Mode | `ollama_real` (no mock fallback) |
| hit_rate@3 | **1.0** |
| Solar cluster top-1 sim | ~0.93 |
| Invoice cluster top-1 sim | ~0.93 |

CI **stays on mock**: `pytest tests/evals/test_retrieval.py` uses `mock_embed` only. Do not point GitHub Actions at Ollama.

## Commands — real embeddings
```powershell
# PATH (Windows install location)
$env:Path = "$env:LOCALAPPDATA\Programs\Ollama;" + $env:Path

# Ensure model
ollama pull nomic-embed-text

cd backend
.\.venv\Scripts\python.exe -m app.rag.reembed
.\.venv\Scripts\python.exe -m tests.evals.run_retrieval_real
# → tests/evals/results/real/retrieval_hit_at_3.json
```

Mock-only (CI / offline):
```powershell
.\.venv\Scripts\python.exe -m app.rag.reembed --mock
.\.venv\Scripts\python.exe -m pytest tests/evals/test_retrieval.py -q
```

## Seed users (manual UI)
```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.seed_demo_users
```

| Role | Email | Password |
|---|---|---|
| owner | `owner@demo.local` | `DemoPass123!` |
| reviewer | `reviewer@demo.local` | `DemoPass123!` |

## Run stack with real Groq
1. Put a real key in `.env` (never commit):
   ```
   GROQ_API_KEY=gsk_...
   ```
2. Start infra + API + UI:
   ```powershell
   # from repo root
   docker compose up -d postgres redis

   cd backend
   .\.venv\Scripts\python.exe run.py

   # other terminal
   cd frontend
   npm run dev
   ```
3. Open `http://localhost:3000`
4. Login as **owner** → create idea → run **Intake** → wait for interrupt.
5. Logout / login as **reviewer** → Approve (SoD: owner cannot decide).
6. Continue Evaluation → Market → Business Case → Critic → Approve each gate until **venture_ready**.
7. Optional: after creating ideas, re-run `python -m app.rag.reembed` so similar-idea RAG uses real vectors.

## Interview line
> "Locally I re-embedded with Ollama nomic-embed-text and measured hit@3=1.0 on real vectors in a separate report; CI still gates on deterministic mock embeddings so we don't depend on GPU/Ollama in GitHub Actions."

## Files
- `.gitignore`
- `backend/app/rag/reembed.py`, `embeddings.py` (normalize + nomic prefixes)
- `backend/tests/evals/run_retrieval_real.py`
- `backend/scripts/seed_demo_users.py`
- `backend/tests/evals/results/real/retrieval_hit_at_3.json` (local artifact; gitignored under `results/`)
- `docs/notes/09-real-rag-and-manual-runbook.md`
