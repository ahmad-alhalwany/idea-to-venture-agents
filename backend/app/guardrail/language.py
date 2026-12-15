"""Auto language tag for the deployment case study.

Uses py3langid (CPU, bundled model, no GPU). This is a heuristic: short
texts are often misclassified, so anything too short or outside en/de/ar
is stored as "unknown" — never forced to English.
"""

from __future__ import annotations

_STUDY = frozenset({"en", "de", "ar"})
# Below this, langid confuses greetings and noise with a real language.
_MIN_LETTERS = 12
# A script span can be shorter than the full text and still count as mixed.
_MIN_SPAN_LETTERS = 4

_detector = None


def _langid():
    global _detector
    if _detector is None:
        import py3langid as langid

        _detector = langid
    return _detector


def _is_arabic(ch: str) -> bool:
    code = ord(ch)
    return (
        0x0600 <= code <= 0x06FF
        or 0x0750 <= code <= 0x077F
        or 0x08A0 <= code <= 0x08FF
        or 0xFB50 <= code <= 0xFDFF
        or 0xFE70 <= code <= 0xFEFF
    )


def _is_latin(ch: str) -> bool:
    if not ch.isalpha() or _is_arabic(ch):
        return False
    code = ord(ch)
    return code < 0x0250 or 0x1E00 <= code <= 0x1EFF


def _letters(text: str) -> int:
    return sum(1 for ch in text if ch.isalpha())


def _spans(text: str) -> tuple[str, str]:
    arabic: list[str] = []
    latin: list[str] = []
    for ch in text:
        if _is_arabic(ch):
            arabic.append(ch)
        elif _is_latin(ch):
            latin.append(ch)
        elif ch.isspace():
            arabic.append(" ")
            latin.append(" ")
    return "".join(arabic), "".join(latin)


def _classify(text: str, *, min_letters: int) -> str:
    if _letters(text) < min_letters:
        return "unknown"
    lang, _score = _langid().classify(text)
    code = (lang or "").split("-")[0].lower()
    if code in _STUDY:
        return code
    return "unknown"


def detect_language(text: str) -> str:
    """Return en, de, ar, mixed, or unknown. Never defaults to en."""
    raw = (text or "").strip()
    if _letters(raw) < _MIN_LETTERS:
        return "unknown"
    arabic, latin = _spans(raw)
    arabic_label = _classify(arabic, min_letters=_MIN_SPAN_LETTERS)
    latin_label = _classify(latin, min_letters=_MIN_SPAN_LETTERS)
    if (
        arabic_label in _STUDY
        and latin_label in _STUDY
        and arabic_label != latin_label
    ):
        return "mixed"
    return _classify(raw, min_letters=_MIN_LETTERS)
