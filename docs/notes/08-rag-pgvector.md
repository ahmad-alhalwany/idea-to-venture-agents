# Step 8 — Real RAG with pgvector

## What we built
- **Embeddings:** `ideas.embedding vector(768)` via Ollama `nomic-embed-text` (mock fallback for CI/$0 offline). Written on idea create.
- **Index:** HNSW on `ideas.embedding` (`vector_cosine_ops`).
- **Similar ideas:** Evaluator retrieves top-5 (`<=>` cosine) and injects IDs into the prompt + `evaluation.similar_idea_ids`.
- **Permission-aware:** similar search uses `get_db_session` + JWT RLS — owners cannot retrieve other owners’ ideas (`tests/test_rag_rls.py`).
- **Knowledge base:** `kb_chunks` table + markdown docs under `backend/data/kb/`; seeded at startup; Evaluator + Business Case cite `source#chunk`.
- **Retrieval eval:** duplicate fixtures + `hit_rate@3` (`tests/evals/test_retrieval.py`) wired into metrics / regression gate (`retrieval_pass_rate`).
- Alembic `0006_rag_pgvector`.

## Why
Priority #3 (LLM quality) + #2 (Permissions): RAG without RLS leaks tenants; evals without hit@k cannot catch embedding/retrieval regressions.

## Files changed
- `backend/alembic/versions/0006_rag_pgvector.py`
- `backend/app/db/models.py` — `embedding`, `KbChunk`
- `backend/app/rag/*` — embeddings, chunking, retrieval, kb_seed
- `backend/data/kb/*.md`
- `backend/app/agents/evaluator.py`, `business_case.py`, `state.py`
- `backend/app/llm/prompts.py`, `routers/ideas.py`, `main.py`
- `backend/tests/test_rag_rls.py`, `tests/evals/test_retrieval.py`, `tests/evals/metrics.py`
- `docs/notes/08-rag-pgvector.md`

## Verify
```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
# → 0006_rag_pgvector

.\.venv\Scripts\python.exe -m pytest tests/test_rag_rls.py tests/evals/test_retrieval.py -q --tb=short

# Optional: pull embed model locally
# ollama pull nomic-embed-text
```

## Interview Q&A
**Q1: How do you keep RAG multi-tenant safe?**  
A: Vector search is plain SQL on `ideas` under the same RLS session (`app.current_user_id` / role). An owner’s query never returns another owner’s rows, even if cosine distance would rank them first.

**Q2: Why measure hit_rate@3 with mock embeddings in CI?**  
A: CI must stay free and deterministic. Mock embeddings preserve token overlap so near-duplicate fixtures still rank together; the gate fails if retrieval logic or fixtures regress, independent of Ollama availability.
