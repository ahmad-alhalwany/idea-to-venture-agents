"""
Shared idea context for all five agents
=======================================

Priority #3: every agent sees the same grounded facts —
idea text, owner clarifications, completed stage outputs, latest reviewer feedback.
"""

from __future__ import annotations

import re
from typing import Any


# 60,000 / 1.200 (thousands) or 49 / 49,90 / 19.90 (decimals)
_NUM = r"(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d{1,2})?)(?!\d)"
# €49, 49€, 49 EUR, EUR 49, 49 euros, 49 per month
_AMOUNT = re.compile(
    rf"(?:€|\beur\b|\beuros?\b)\s*{_NUM}"
    rf"|{_NUM}\s*(?:€|\beur\b|\beuros?\b|(?=\s*(?:per\s+month|/\s*mo)))",
    re.IGNORECASE,
)
_PRICE_AFTER = re.compile(
    r"per\s+(?:user|seat|month|licen[cs]e)|/\s*(?:mo|month|user|seat)|monthly|a\s+month|pro\s+monat",
    re.IGNORECASE,
)
_PRICE_BEFORE = re.compile(r"price|pricing|charge|fee|subscription|cost[s]?\s+(?:is|are)\s*$", re.IGNORECASE)
_NOT_PRICE_BEFORE = re.compile(r"budget|invest|funding|capex|salar|revenue|raise|loan|grant", re.IGNORECASE)


def _parse_number(raw: str) -> float:
    # A separator followed by exactly 3 digits is a thousands separator, else decimal
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
        return float(re.sub(r"[.,]", "", raw))
    return float(raw.replace(",", "."))


def extract_eur_amounts(text: str | None) -> list[float]:
    """Every EUR amount written in the text (budgets, prices, costs), in order."""
    if not text:
        return []
    return [_parse_number(m.group(1) or m.group(2)) for m in _AMOUNT.finditer(text)]


def extract_owner_price_eur(owner_answers: str | None) -> float | None:
    """Pick the EUR amount the owner states as the monthly price, not budgets or costs."""
    if not owner_answers or not owner_answers.strip():
        return None
    text = owner_answers.strip()
    best: tuple[int, float] | None = None
    for m in _AMOUNT.finditer(text):
        val = _parse_number(m.group(1) or m.group(2))
        if not 0 < val < 100_000:
            continue
        before = text[max(0, m.start() - 40):m.start()]
        after = text[m.end():m.end() + 30]
        score = 2 * bool(_PRICE_AFTER.search(after)) + bool(_PRICE_BEFORE.search(before))
        if _NOT_PRICE_BEFORE.search(before):
            score -= 3
        if score >= 0 and (best is None or score > best[0]):
            best = (score, val)
    return best[1] if best else None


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
