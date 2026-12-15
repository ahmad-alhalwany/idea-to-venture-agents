"""Audit meta is ids, counts, and short enums. Free text is stored as a hash only."""

from __future__ import annotations

import hashlib
import json
from typing import Any

# Keys that must never be stored verbatim (idea text, comments, answers).
_TEXT_KEYS = frozenset(
    {
        "title",
        "description",
        "comment",
        "answers",
        "answer",
        "text",
        "snippet",
        "feedback",
        "reason",
        "owner_answers",
        "human_comment",
        "reviewer_feedback",
    }
)


def _sha256(value: Any) -> str:
    raw = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def sanitize_audit_meta(meta: dict[str, Any]) -> dict[str, Any]:
    """
    Keep booleans, numbers, short tokens, and lists of short tokens.
    Replace known free-text keys (and any long string) with sha256.
    """
    out: dict[str, Any] = {}
    for key, value in meta.items():
        if key in _TEXT_KEYS:
            out[f"{key}_sha256"] = _sha256(value)
            continue
        if isinstance(value, bool) or isinstance(value, int) and not isinstance(value, bool):
            out[key] = value
            continue
        if isinstance(value, float):
            out[key] = value
            continue
        if value is None:
            out[key] = None
            continue
        if isinstance(value, str) and len(value) <= 64:
            out[key] = value
            continue
        if (
            isinstance(value, list)
            and all(isinstance(item, str) and len(item) <= 64 for item in value)
        ):
            out[key] = value
            continue
        out[f"{key}_sha256"] = _sha256(value)
    return out
