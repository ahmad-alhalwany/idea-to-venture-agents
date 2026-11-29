# 13 — No silent mock, market search queries, similar-idea titles

## Regression: Market returned mock while `.env` had `LLM_MODE=real`

### What we saw
- SSE: `provider=mock`, `0ms`
- Output: `[MOCK] ~€500M`, `CompetitorA` / `CompetitorB`

### Root cause (not a Market-only mock path)
1. **Market agent has no private mock path** — it only calls `call_llm_structured` (verified by AST test). Mock payload `[MOCK] ~€500M` / `CompetitorA` lives only in `call_llm_mock` inside the wrapper.
2. `call_llm_mock` runs **only** when `llm_mode() == "mock"`.
3. Clean process import (no `LLM_MODE` in the OS env) → `settings.llm_mode == "real"` from root `.env`. Process env **overrides** `.env` — a shell that exported `LLM_MODE=mock` (e.g. after pytest) will start an API that mocks while the file still says `real`.
4. At regression time we also found **two** `run.py` processes (venv + system Python). A stale process can serve `/market-stream` while another terminal’s `.env` already says `real`.

`.env` was **not** changed in this step (`LLM_MODE=real` already).

### Fix
- Kill duplicate API processes; start a single venv `run.py`.
- Wrapper message on empty providers: `refusing silent mock`.
- Tests: every agent schema under `LLM_MODE=real` + empty keys → `LLMAllProvidersFailed`, never mock.
- AST: agent modules must not contain `call_llm_mock`.

## Market web search queries
Previously: `f"{title} market competitors Europe"` → DDGS treated the title like a product name (“Smart invoice”).

Now:
1. LLM returns `MarketSearchQueries` (2–3 queries from problem / market / competitors + reviewer feedback).
2. DuckDuckGo runs those queries; hits + `search_queries` stored on `market_analysis` for the UI.

## Evaluation similar ideas
Prompt: if the similar list is non-empty, do not say “none”.
API/UI: `similar_ideas: [{id, title}]` with links — not raw UUID dumps under a contradictory summary.

## Commands
```powershell
# single API
Get-Process python | ...  # ensure one run.py
cd backend
.\.venv\Scripts\python.exe run.py

.\.venv\Scripts\python.exe -m pytest tests/test_llm_no_silent_mock.py tests/test_market_search_queries.py -q
```

## Interview line
> "When Market looked like mock under LLM_MODE=real I traced it to process/env mismatch, not a side door in the agent — then locked real mode with per-schema tests and moved web search to LLM-generated queries so DuckDuckGo doesn't treat the idea title as a product brand."
