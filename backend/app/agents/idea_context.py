"""
Shared idea context for all five agents
=======================================

Priority #3: every agent sees the same grounded facts —
idea text, owner clarifications, completed stage outputs, latest reviewer feedback.
"""

from __future__ import annotations

import re
from typing import Any


# €49, 49€, 49 EUR, EUR 49, $49 — capture the number near a currency hint
_PRICE_PATTERNS = (
    re.compile(
        r"(?:€|eur|euro)\s*([0-9]+(?:[.,][0-9]+)?)",
        re.IGNORECASE,
    ),
    re.compile(
        r"([0-9]+(?:[.,][0-9]+)?)\s*(?:€|eur|euro)(?:\s*/\s*mo(?:nth)?)?",
        re.IGNORECASE,
    ),
    re.compile(
        r"([0-9]+(?:[.,][0-9]+)?)\s*(?:per\s+month|/mo(?:nth)?)",
        re.IGNORECASE,
    ),
)


def extract_owner_price_eur(owner_answers: str | None) -> float | None:
    """Parse the first plausible EUR monthly price from owner clarification text."""
    if not owner_answers or not owner_answers.strip():
        return None
    text = owner_answers.strip()
    for pat in _PRICE_PATTERNS:
        m = pat.search(text)
        if not m:
            continue
        raw = m.group(1).replace(",", ".")
        try:
            val = float(raw)
        except ValueError:
            continue
        if 0 < val < 100_000:
            return val
    return None


def build_idea_context(
    *,
    title: str,
    description: str,
    owner_answers: str | None = None,
    owner_stated_price_eur: float | None = None,
    evaluation: dict[str, Any] | None = None,
    market_analysis: dict[str, Any] | None = None,
    business_case: dict[str, Any] | None = None,
    reviewer_feedback: str | None = None,
) -> str:
    """
    Common prompt header for Intake / Evaluator / Market / Business Case / Critic.
    Completed stages are optional — omit until they exist.
    """
    parts: list[str] = [
        "## Idea context (shared)",
        f"**Title:** {title}",
        f"**Description:** {description}",
    ]

    if owner_answers and owner_answers.strip():
        parts.append(
            "**Owner answers (Intake clarifications):**\n" + owner_answers.strip()
        )
    price = owner_stated_price_eur
    if price is None:
        price = extract_owner_price_eur(owner_answers)
    if price is not None:
        parts.append(
            f"**Owner-stated price (parsed):** €{price:g}/mo "
            "(Business Case price_per_month must match this number)."
        )

    if evaluation:
        parts.append(
            "**Completed stage — Evaluation:**\n"
            f"- score: {evaluation.get('score')}\n"
            f"- recommendation: {evaluation.get('recommendation')}\n"
            f"- summary: {evaluation.get('summary', '')}"
        )

    if market_analysis:
        parts.append(
            "**Completed stage — Market Analysis:**\n"
            f"- market_size: {market_analysis.get('market_size')}\n"
            f"- opportunity_score: {market_analysis.get('opportunity_score')}\n"
            f"- recommendation: {market_analysis.get('recommendation')}\n"
            f"- insights: {market_analysis.get('key_insights')}"
        )

    if business_case:
        # Prefer Python finance block when present (Critic must audit this)
        finance = business_case.get("finance") or business_case
        parts.append(
            "**Completed stage — Business Case (Python-computed finance):**\n"
            f"{finance}"
        )

    if reviewer_feedback and reviewer_feedback.strip():
        parts.append(
            "**Latest reviewer feedback:**\n" + reviewer_feedback.strip()
        )

    return "\n\n".join(parts)
