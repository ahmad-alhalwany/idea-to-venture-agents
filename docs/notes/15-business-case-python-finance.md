# 15 — Business Case: shared context, Python finance, owner price

## Why
Manual Groq run: Critic flagged impossible break-even; owner €49 was ignored;
LLM invented totals. Fix: shared context for all agents + deterministic maths.

## Shared context (`build_idea_context`)
Every agent prompt starts from the same block:
- idea title/description
- `owner_answers` (+ parsed `owner_stated_price_eur`)
- completed stage outputs (evaluation / market / business finance)
- latest `reviewer_feedback`

Wired in Intake, Evaluator, Market, Business Case, Critic streams via
`_load_owner_context()` + state fields.

## Finance model (`compute_finance`)
- `cost_items[].cost_type`: `one_time` | `monthly`
- Break-even month m when:
  `sum(revenue[1..m]) - sum(monthly_costs[1..m]) >= sum(one_time)`
- Horizon **36** months (customers padded with last headcount)
- If never: `break_even_label = "not reached within 36 months (…)"`
  e.g. `monthly costs > monthly revenue`

## Owner price validation
- Parsed at Intake clarification save → `owner_stated_price_eur`
- Business Case compares LLM `price_per_month`; mismatch → `price_conflict`
  (surface in UI + Critic prompt) — not only `source=owner`

## Critic
Receives **Python `finance` dict** as authoritative numbers, plus
`price_conflict` / assumptions — not free-text LLM totals.

## Context matrix

| Agent | owner_answers | prior stages | reviewer_feedback |
|-------|---------------|--------------|-------------------|
| Intake | ✓ | — | ✓ |
| Evaluator | ✓ | — | ✓ |
| Market | ✓ | evaluation | ✓ |
| Business Case | ✓ | evaluation + market | ✓ |
| Critic | ✓ | eval + market + **finance** | ✓ |

## Tests
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_business_finance.py tests/test_llm_no_silent_mock.py -q
```

## Interview line
> "We stopped inventing break-even in the LLM — assumptions carry one_time vs monthly costs, Python computes a 36-month break-even, owner €49 is parsed and conflict-checked, and every agent including Critic shares the same idea context block."
