"""
Detect numeric claims in Evaluator output that are not grounded in the input.

Used by evals (Priority #3 LLM quality) — not a runtime gate.
"""

from __future__ import annotations

import re

# € amounts, plain integers with units, percentages, month ranges
_NUMBER_PATTERNS = [
    re.compile(r"€\s*[\d.,]+\s*[kKmMbB]?(?:\s*(?:million|billion))?", re.I),
    re.compile(r"\b\d{1,3}(?:[.,]\d+)?\s*%"),
    re.compile(r"\b\d{1,3}\s*[-–]\s*\d{1,3}\s*%"),
    re.compile(r"\b(?:within\s+)?\d{1,3}\s*[-–]\s*\d{1,3}\s*months?\b", re.I),
    re.compile(r"\b\d{1,3}\s*months?\b", re.I),
    re.compile(r"\b\d{1,3}(?:[.,]\d+)?\s*(?:million|billion|M|B)\b", re.I),
]


def extract_numeric_claims(text: str) -> list[str]:
    found: list[str] = []
    for pat in _NUMBER_PATTERNS:
        for m in pat.finditer(text or ""):
            claim = m.group(0).strip()
            if claim and claim not in found:
                found.append(claim)
    return found


def unsupported_numeric_claims(
    output_text: str,
    *,
    source_text: str,
    allow_assumption_prefix: bool = True,
) -> list[str]:
    """
    Return numeric phrases in output_text that do not appear in source_text.

    If a claim sits on a line/sentence containing 'assumption', it is allowed
    when allow_assumption_prefix is True.
    """
    source_norm = re.sub(r"\s+", " ", (source_text or "").lower())
    unsupported: list[str] = []
    for claim in extract_numeric_claims(output_text):
        claim_norm = re.sub(r"\s+", " ", claim.lower())
        if claim_norm in source_norm:
            continue
        # also allow if digits-only core appears in source (e.g. "4 months" vs "4")
        digits = re.findall(r"\d+", claim)
        if digits and all(d in source_norm for d in digits) and "%" not in claim and "€" not in claim:
            # still require unit context loosely present
            if any(u in source_norm for u in ("month", "%", "€", "euro", "million")):
                continue
        if allow_assumption_prefix:
            text_l = output_text or ""
            allowed = False
            for m in re.finditer(re.escape(claim), text_l, flags=re.I):
                window = text_l[max(0, m.start() - 80) : m.end() + 10].lower()
                if "assumption" in window:
                    allowed = True
                    break
            if allowed:
                continue
        unsupported.append(claim)
    return unsupported
