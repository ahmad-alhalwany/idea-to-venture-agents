# 12 — Evaluator quality, criterion scores, Groq structured output

## Why Evaluation does not auto-start after Intake approve
**Intentional.** After Intake → `evaluation` stage, the UI shows **Start AI Evaluation**.
Reasons (Priority #4 Operations + #1 HITL):
1. **Cost control** — each stage is an LLM call (tokens/€); reviewer/owner choose when to spend.
2. **Human gate rhythm** — approve Intake ≠ "burn the next agent immediately"; same pattern for Market/Business/Critic.
3. **Retry / edit** — operator can fix idea text or wait before paying for Evaluation.

Not a missing `advance_stage` hook.

## Unsupported claims (Evaluator)
**Symptom:** Groq invented "accounting ecosystem", named competitors, and break-even % not in the idea.

**Fix:**
- `EVALUATOR_SYSTEM` — evidence rules: numbers only from idea / clarifications / cited source; else `assumption:`; no financial forecasts (Market/Business Case job).
- `eval_claims.unsupported_numeric_claims` + fixture `eval-011-sparse` + real-LLM eval.

## Criterion scores (evaluation_criteria.md)
Schema + UI now require per-criterion `{score, reason}`:
`feasibility`, `innovation`, `risk`, `strategic_fit` (plus overall `score`).

## Market Analysis: `functions.MarketAnalysisResult`
**Error:** `ValueError: Unknown tool type: 'functions.MarketAnalysisResult'. Available tools: MarketAnalysisResult`

**Cause:** Default LangChain path is `method=function_calling`. Groq **gpt-oss** sometimes returns the tool name with an OpenAI-style `functions.` prefix. `PydanticToolsParser` only registered `MarketAnalysisResult` → hard fail.

**Why Intake / Evaluation often worked:** flat schemas (`IntakeResult`, `EvaluationResult`) are less likely to hit the bad name; nested `MarketAnalysisResult` (list of competitors) triggered the prefix more often. Same model — intermittent tool naming.

**Fix (wrapper only):**
1. Prefer `method=json_schema` when installed `langchain-groq` supports it; else **`json_mode`** for Groq (avoids tool names entirely — our pinned package has no `json_schema` yet).
2. `structured_repair.normalize_tool_call_name` / repair when `include_raw` parse fails on `functions.*` (safety net if function_calling is used).
3. One parse/validation **retry** with a correction HumanMessage before the next provider.

## Similar ideas (invoice vs IT ticket)
Demo seed includes both invoice OCR and an IT ticket decoy. Retrieval test asserts invoice query ranks the invoice idea first (same `embedding_model`).

## Local Ollama chat fallback
Mandatory: `ollama pull llama3.2` and `OLLAMA_CHAT_MODEL=llama3.2` (see notes/09).

## Demo reset
```powershell
.\.venv\Scripts\python.exe -m scripts.reset_demo_db
```

## Tests
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_structured_repair.py tests/test_similar_invoice_ranks.py tests/evals/test_evaluator.py -q --tb=line
```

## Interview line
> "gpt-oss returned tool calls as functions.MarketAnalysisResult which broke LangChain's parser; I switched Groq structured output to json_schema, added a single-place name repair + parse retry, and tightened the Evaluator prompt so fabricated market numbers must be labeled assumption or fail the sparse-idea eval."
