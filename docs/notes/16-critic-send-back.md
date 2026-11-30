# 16 — Critic send-back to earlier stage

## Why
When Critic recommends **Revise**, re-running Critic alone does not fix a bad
Business Case. The reviewer needs to return the idea to an earlier stage with
the Critic findings as `reviewer_feedback`.

Serves: **#1 Human approval** (reviewer chooses the revision path).

## Behaviour
- New decision: `send_back` on `POST /ideas/{id}/critic-decide`
- Body: `{ decision: "send_back", comment: "...", send_back_to: "business_case" }`
- Allowed targets: `intake | evaluation | market_analysis | business_case`
- Comment required
- Feedback = Critic weaknesses/contradictions/missing + reviewer notes
- `approvals`: decision=`send_back`, `edit_payload={send_back_to, feedback, …}`
- `audit_logs`: `approval_decided` with meta `{from_stage, to_stage, send_back: true}` (IDs only)
- UI: dropdown + Send back; on success starts the target stage stream with feedback
- Downstream StageRuns → `stale` (see notes/17); pipeline hides them until re-run

## Tests
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_send_back.py tests/test_stale_on_send_back.py -q
```

## Interview line
> "After Critic said revise I added a send-back decision so the reviewer can move the idea to Business Case with Critic findings as feedback — recorded in approvals and the audit hash chain without storing free text in audit meta."
