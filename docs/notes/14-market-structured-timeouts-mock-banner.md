# 14 — Market structured failures, per-provider timeouts, MOCK banner

## Diagnosis (Market real-mode double failure)

### Groq
Error shape:
`Failed to parse MarketAnalysisResult from completion {"market_size_estimate": "€10–12M … subscri…`

Two causes stacked:
1. **Schema mismatch** — model used `market_size_estimate` instead of `market_size`.
2. **Truncation** — JSON cut mid-string → almost certainly `finish_reason=length` / low `max_tokens`.

Retry **did** exist before (one correction HumanMessage), but logs did not prove the ValidationError payload was what the model saw. Now logs print:
- full `raw=…`
- `validation=…`
- `retry once WITH correction hint` + hint preview
- `retry STILL failed` if the second attempt dies

Fixes:
- Accept aliases (`market_size_estimate`, `is_assumption`) via Pydantic `AliasChoices`.
- Keep `market_size` short + `market_size_is_assumption`.
- Raise Groq `max_tokens` (default 4096; Market analysis request uses 4096).
- Persist `finish_reason` on `llm_calls` (Alembic `0010`).

### Ollama
`timeout after 45s` — same wall-clock as Groq. Local models need cold-start headroom.

Fixes:
- Per-provider timeouts: Groq 30s / Gemini 45s / Ollama **180s** (settings).
- `warmup_ollama()` on API startup (tiny ping).
- Compact DuckDuckGo snippets in the Market prompt when Ollama is in the chain.

## Small guards
1. `tests/conftest.py` — autouse `get_settings.cache_clear()`; rule: use `monkeypatch.setenv`, never permanent `os.environ`.
2. UI sticky **MOCK MODE** banner from `GET /config` (`llm_mode`).
3. Stage failure UI lists `• provider: short reason`; raw detail stays in logs / `llm_calls`.

## Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest `
  tests/test_structured_parse_failures.py `
  tests/test_llm_env_isolation.py `
  tests/test_llm_no_silent_mock.py `
  tests/test_market_search_queries.py -q
```

## Interview line
> "When Groq returned a truncated JSON with renamed fields I logged raw + ValidationError, aliased the schema, raised max_tokens, and gave Ollama its own 180s timeout with a startup warm-up so fallback is real — not a second timeout."
