# Step 9 — Real RAG locally + manual UI runbook

## What we did
1. Hardened `.gitignore` (`.env`, secrets, `__pycache__`, `node_modules`, venv, docker volume dirs, eval result JSON).
2. Installed/used **Ollama** + pulled **`nomic-embed-text`**.
3. One-shot re-embed: `python -m app.rag.reembed` (ideas + KB with real vectors, L2-normalized, nomic task prefixes).
4. Hardened retrieval eval (≥16 cases) + real Ollama report (separate from mock CI):
   - Full dump (gitignored): `backend/tests/evals/results/real/retrieval_hit_at_3.json`
   - Tracked summary: `docs/notes/retrieval-real-summary.md` (hit@1 / hit@3 / MRR / FP)
5. Seeded demo users for UI walkthrough.
6. Documented Groq + UI path Intake → venture_ready.

## Real retrieval result (hardened suite)

See **`docs/notes/retrieval-real-summary.md`** for the latest committed numbers (hit@1, hit@3, MRR, FP by type, misranks). Re-run `python -m tests.evals.run_retrieval_real` after Ollama is up to refresh both the local JSON and that summary.

| Metric | Notes |
|---|---|
| Model | `nomic-embed-text` @ 768d |
| Mode | `ollama_real` (no mock fallback) |
| Total cases | **16** (paraphrase 6 · cross_lingual 5 · same_domain_negative 5) |
| FP definition | hard_neg outranks best relevant; OR pure-neg top-1 sim ≥ **0.72** |

### Threshold honesty (0.72)
حد الـ **0.72** انختار على **نفس الـ 16 حالة** المستخدمة في التقرير (ما في held-out split). هيدا leakage بسيط مقبول للتمرين المحلي، بس **بنظام حقيقي لازم يتحدد الـ cutoff على بيانات منفصلة** (validation set) قبل ما نعتمده للـ production duplicate-flagging.

CI **stays on mock**: `pytest tests/evals/test_retrieval.py` asserts paraphrase hit@3 only with `mock_embed`. Do not point GitHub Actions at Ollama. Workflow file unchanged.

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
> "I hardened retrieval eval to 16 cases with hit@1/hit@3/MRR and same-domain false positives on real nomic; I also documented that the 0.72 duplicate threshold was tuned on that same set so production would need a held-out cutoff — CI still gates only on deterministic mock paraphrase hit@3."

## Files
- `.gitignore`
- `backend/app/rag/reembed.py`, `embeddings.py` (normalize + nomic prefixes)
- `backend/tests/evals/test_retrieval.py` (16 fixtures + hit@3 + FP helpers)
- `backend/tests/evals/run_retrieval_real.py` (hit@1 / hit@3 / MRR + misrank print)
- `backend/scripts/seed_demo_users.py`
- `backend/tests/evals/results/real/retrieval_hit_at_3.json` (local artifact; gitignored)
- `docs/notes/retrieval-real-summary.md` (tracked numbers summary)
- `docs/notes/09-real-rag-and-manual-runbook.md`
