"""
Market insight grounding — every insight cites [n] or is an assumption
======================================================================

Priority #3 (LLM quality): reviewers must see whether a claim came from
live research or from the model inventing.
"""

from __future__ import annotations

import re

_CITE_RE = re.compile(r"\[(\d+)\]")
_ASSUMPTION_RE = re.compile(r"^\s*assumption\s*:", re.IGNORECASE)


def insight_is_grounded(text: str, *, max_source_n: int) -> bool:
    """True if insight has assumption: or a cite in [1..max_source_n]."""
    if not (text or "").strip():
        return False
    if _ASSUMPTION_RE.search(text):
        return True
    if max_source_n <= 0:
        # No research → only assumption: counts as grounded
        return False
    for m in _CITE_RE.finditer(text):
        n = int(m.group(1))
        if 1 <= n <= max_source_n:
            return True
    return False


def ensure_insights_grounded(
    insights: list[str] | None,
    *,
    max_source_n: int,
) -> list[str]:
    """
    Post-process LLM insights:
    - keep as-is when already cited / assumption
    - prefix 'assumption:' when neither (and when no sources exist)
    - drop empty strings
    """
    out: list[str] = []
    for raw in insights or []:
        text = (raw or "").strip()
        if not text:
            continue
        if insight_is_grounded(text, max_source_n=max_source_n):
            out.append(text)
            continue
        if _ASSUMPTION_RE.search(text):
            out.append(text)
        else:
            out.append(f"assumption: {text}")
    return out
