# 18 — Market sources filter + regression evals

## Why (Priority #3 LLM quality)
Manual Groq run showed:
1. Irrelevant / ad-like hits (e.g. **Ranorex**) in Market sources
2. **Source #8** title glued to the next result (DDG HTML quirk) + UI listed
   sources the LLM never saw (prompt capped at 4 for Ollama, UI showed 8)
3. Insights without `[n]` or `assumption:`

Also locked the earlier Business Case catches into evals: owner €49, break-even
from Python, bare insights.

## Market sources
- `normalize_title` — split `WordWord` / `2024Best` glues
- `is_likely_ad` + `filter_search_hits` (relevance vs query + idea context)
- `search_web(..., context=, filter_noise=True)` over-fetches then filters
- `prompt_hits` == `sources` list (citation indices match UI)
- `ensure_insights_grounded` post-process: bare claim → `assumption: …`
- Prompt HARD RULE: every insight cites `[n]` or starts with `assumption:`

## Regression evals (`tests/evals/test_regression_cases.py`)
| Case | Gate |
|------|------|
| Owner €49 extract + conflict | unit |
| Owner €49 with real LLM | `@requires_real_llm` |
| Break-even = `compute_finance` | unit (impossible BE → not reached) |
| Bare insight → assumption | unit |
| Cite `[8]` with only 4 sources | rejected → assumption |

## Tests
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_search.py tests/test_market_citations.py tests/evals/test_regression_cases.py -q
```

## Interview line
> "After a Groq run polluted Market with Ranorex ads and a glued source-#8 title, I filtered DuckDuckGo hits by relevance, aligned citation indices with the prompt, and post-processed insights so every claim is either [n] or assumption: — then locked owner-price and break-even into regression evals."
