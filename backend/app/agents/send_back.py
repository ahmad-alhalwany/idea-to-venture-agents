"""
Send idea back from Critic to an earlier stage
==============================================

Priority #1 (Human approval): reviewer chooses where to revise after Critic.
Feedback carries Critic findings + reviewer notes into the next stage run.
Later-stage outputs are marked stale until the pipeline re-runs them.
"""

from __future__ import annotations

from typing import Any


def format_contradiction(c: Any) -> str:
    """'issue [a.agent.field vs b.agent.field]'; legacy rows were plain strings."""
    if isinstance(c, str):
        return c
    return f"{c['issue']} [{c['a']['agent']}.{c['a']['field']} vs {c['b']['agent']}.{c['b']['field']}]"

# Linear pipeline order (excluding terminal venture_ready / rejected)
PIPELINE_ORDER = (
    "intake",
    "evaluation",
    "market_analysis",
    "business_case",
    "critic",
)

# Stages earlier than Critic (not critic / venture_ready / rejected)
SEND_BACK_TARGETS = frozenset(
    {
        "intake",
        "evaluation",
        "market_analysis",
        "business_case",
    }
)


def is_valid_send_back_target(stage: str | None) -> bool:
    return bool(stage) and stage in SEND_BACK_TARGETS


def stages_after(target: str) -> list[str]:
    """Stages downstream of target — their outputs become stale on send-back."""
    if target not in PIPELINE_ORDER:
        return []
    idx = PIPELINE_ORDER.index(target)
    return list(PIPELINE_ORDER[idx + 1 :])


def compose_send_back_feedback(
    *,
    critique: dict | None,
    reviewer_comment: str,
    target_stage: str,
) -> str:
    """Build reviewer_feedback for the target stage stream."""
    c = critique or {}
    parts: list[str] = [
        f"Sent back from Critic → {target_stage}.",
        f"Critic recommendation: {c.get('recommendation', 'unknown')}.",
        f"Overall risk: {c.get('overall_risk', 'unknown')}.",
    ]
    weaknesses = c.get("weaknesses") or []
    if weaknesses:
        parts.append("Weaknesses:\n" + "\n".join(f"- {w}" for w in weaknesses))
    contradictions = c.get("contradictions") or []
    if contradictions:
        parts.append("Contradictions:\n" + "\n".join(f"- {format_contradiction(x)}" for x in contradictions))
    missing = c.get("missing_info") or []
    if missing:
        parts.append("Missing info:\n" + "\n".join(f"- {m}" for m in missing))
    note = (reviewer_comment or "").strip()
    if note:
        parts.append(f"Reviewer notes:\n{note}")
    return "\n\n".join(parts)
