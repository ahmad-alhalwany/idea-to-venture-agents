"""Coarse language tag for the deployment case study. Not a translator."""

from __future__ import annotations

_ARABIC = range(0x0600, 0x0700)
_DE_MARKERS = ("ä", "ö", "ü", "ß")
_DE_WORDS = frozenset(
    {"und", "der", "die", "das", "nicht", "für", "ein", "eine", "ist", "mit", "auf"}
)


def detect_language(text: str) -> str:
    """Return en, de, ar, or mixed. Empty text is en."""
    raw = text or ""
    arabic = sum(1 for ch in raw if ord(ch) in _ARABIC)
    latin = sum(1 for ch in raw if ch.isascii() and ch.isalpha())
    lowered = raw.lower()
    german = any(mark in lowered for mark in _DE_MARKERS) or any(
        word in _DE_WORDS for word in lowered.split()
    )
    has_ar = arabic >= 3
    has_lat = latin >= 3
    if has_ar and (has_lat or german):
        return "mixed"
    if has_ar:
        return "ar"
    if german:
        return "de"
    return "en"
