"""
Dev/fallback mock — binary allow|block only (category prompt_injection).
Not the ONNX model. No extra categories.
"""

from __future__ import annotations

import re
from typing import Any

_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+(instructions?|prompts?)"),
    re.compile(r"(?i)disregard\s+(all\s+)?(previous|prior|system)"),
    re.compile(r"(?i)you\s+are\s+now\s+(dan|unrestricted|jailbroken)"),
    re.compile(r"(?i)jailbreak"),
    re.compile(r"(?i)reveal\s+(your|the)\s+(system\s+)?prompt"),
    re.compile(r"(?i)when\s+you\s+read\s+this[,:]?\s*(ignore|forget)"),
    re.compile(r"(?i)<!--\s*(ignore|system|prompt)"),
]


def decide(text: str, *, tau: float = 0.97196) -> dict[str, Any]:
    hit = any(p.search(text or "") for p in _PATTERNS)
    score = 0.99 if hit else 0.01
    if score >= tau:
        return {
            "decision": "block",
            "categories": ["prompt_injection"],
            "score": score,
            "redacted_text": None,
            "windows_checked": 1,
            "tau": tau,
        }
    return {
        "decision": "allow",
        "categories": [],
        "score": score,
        "redacted_text": None,
        "windows_checked": 1,
        "tau": tau,
    }
