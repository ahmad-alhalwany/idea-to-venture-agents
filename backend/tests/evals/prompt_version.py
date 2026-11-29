"""
Prompt version fingerprint for eval archives.
=============================================
أي تغيير في prompts.py يغيّر الـ hash → نستطيع مقارنة جودة النسخ.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

_PROMPTS_FILE = Path(__file__).resolve().parents[2] / "app" / "llm" / "prompts.py"


def prompts_sha256(length: int = 12) -> str:
    """Short content hash of prompts.py (stable across machines)."""
    raw = _PROMPTS_FILE.read_bytes()
    return hashlib.sha256(raw).hexdigest()[:length]


def prompt_version_label() -> str:
    """Human-usable label: prompts-<hash>."""
    return f"prompts-{prompts_sha256()}"
