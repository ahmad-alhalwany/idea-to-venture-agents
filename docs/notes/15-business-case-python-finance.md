# 15 — Business Case: assumptions from LLM, maths in Python

## Why
Manual Groq run: Critic correctly flagged break-even **18 months** as impossible
when Y1 revenue was ~€6k and costs €35–45k. Root cause: the LLM invented totals.
Separately, the owner stated **€49/mo** but Business Case never received
`owner_answers` (only Intake did).

Serves: **#3 LLM quality** (auditable numbers) and **#4 Operations** (Critic can
recompute).

## Context reaching each agent (after this change)

| Agent | title/desc | owner_answers | prior stages | reviewer_feedback |
|-------|------------|---------------|--------------|-------------------|
| Intake | ✓ | ✓ (in/out) | — | ✓ |
| Evaluator | ✓ | ✗ (later) | — | ✓ |
| Market | ✓ | ✗ (later) | evaluation | ✓ |
| Business Case | ✓ | **✓ from last intake** | evaluation + market | ✓ |
| Critic | ✓ | ✗ (later) | eval + market + business | ✓ |

## Design
1. LLM schema = assumptions only: `price_per_month`, `price_source`,
   `customers_by_month`, `cost_items[{name,amount_eur,source}]`, risks, viability, reco.
2. `app.agents.finance.compute_finance()` computes:
   - monthly revenue = customers × price
   - total cost = Σ cost_items
   - break-even = first month cumulative revenue ≥ total cost (else `null`)
3. Prompt rule: if owner stated a price → `price_per_month` must match, `price_source=owner`.
4. UI shows Python totals + assumption sources.

## Tests
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_business_finance.py tests/test_llm_no_silent_mock.py -q
```

## Interview line
> "We stopped letting the LLM invent break-even — it only proposes priced assumptions with sources, Python computes revenue and break-even, and owner clarifications like €49/mo are wired into the Business Case prompt so the model can't silently ignore them."
