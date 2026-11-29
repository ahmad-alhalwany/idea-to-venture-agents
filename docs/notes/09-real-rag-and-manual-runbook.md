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

### Bugfix: q-invoice similarity ~0.04
السبب: خلط فضاء **mock** مع **nomic-embed-text** (البصمة: cosine ≈ 0.02–0.04). الـ prefixes والـ L2 والـ cosine كانوا صح؛ المشكلة provenance.
- أضفنا `embedding_model` على `ideas` / `kb_chunks` (Alembic `0007`).
- الـ client صار يفضّل `/api/embed` + رفض mock-fingerprint بوضع real.
- بعد `reembed`: كل الصفوف `nomic-embed-text`؛ paraphrase FP **0.17 → 0.0** و q-invoice sims **~0.9**.
التفاصيل والأرقام قبل/بعد: `docs/notes/retrieval-real-summary.md`.

CI **stays on mock**: `pytest tests/evals/test_retrieval.py` asserts paraphrase hit@3 only with `mock_embed`. Do not point GitHub Actions at Ollama. Workflow file unchanged.

## Commands — real embeddings + chat fallback
```powershell
# PATH (Windows install location)
$env:Path = "$env:LOCALAPPDATA\Programs\Ollama;" + $env:Path

# REQUIRED before local run — embeddings + chat fallback (Groq → Gemini → Ollama)
ollama pull nomic-embed-text
ollama pull llama3.2

# .env must set:
#   OLLAMA_CHAT_MODEL=llama3.2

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

## Demo reset (before recording)
Wipes ideas/runs/approvals/llm_calls and seeds **realistic** demo ideas only
(invoice OCR, predictive maintenance, IT ticket decoy, … — no "Pipeline refresh test idea"):
```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.reset_demo_db
# offline embeddings:
.\.venv\Scripts\python.exe -m scripts.reset_demo_db --mock-embed
```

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
> "When invoice paraphrases scored ~0.04 cosine I traced it to mixing mock and nomic embedding spaces, added an embedding_model column, hardened the Ollama client with a mock fingerprint check, re-embedded, and paraphrase FP dropped to zero while CI stayed on deterministic mock hit@3."

## Files
- `.gitignore`
- `backend/alembic/versions/0007_embedding_model.py`
- `backend/app/rag/reembed.py`, `embeddings.py`, `retrieval.py`, `kb_seed.py`
- `backend/tests/evals/test_retrieval.py` (16 fixtures + hit@3 + FP helpers)
- `backend/tests/evals/run_retrieval_real.py` (hit@1 / hit@3 / MRR + mock contamination guard)
- `backend/scripts/seed_demo_users.py`
- `backend/tests/evals/results/real/retrieval_hit_at_3.json` (local artifact; gitignored)
- `docs/notes/retrieval-real-summary.md` (tracked before/after summary)
- `docs/notes/09-real-rag-and-manual-runbook.md`
