# 11 — Owner Intake Clarifications

## Why
When Intake returns `needs_clarification`, the **owner** (not the reviewer) answers
the gaps. Reviewer still owns the approval gate (HITL / SoD).

## Design
- Field: `owner_answers` (separate from `reviewer_feedback`)
- Max **2** answer rounds; then escalate with note **still incomplete**
- Each submit → `audit_logs` event `intake_owner_answers` (IDs + round/count only)

## API
- `POST /ideas/{id}/intake-clarifications` `{ "answers": ["...", "..."] }` — owner only
- `GET /ideas/{id}/intake-stream` inherits `owner_answers` + `clarification_round` from last intake run

## Migration
- `0009_audit_intake_owner_answers` — extends `audit_logs.event_type` CHECK

## Test
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_intake_clarifications.py -q
```
