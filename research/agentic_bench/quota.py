"""Groq throttle and daily-quota stop. Cache hits do not count."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

_KEYISH = re.compile(r"(gsk_[A-Za-z0-9]+|sk-[A-Za-z0-9]+|AIza[A-Za-z0-9_\-]+|Bearer\s+[A-Za-z0-9._\-]+)")


def redact(text: str) -> str:
    return _KEYISH.sub("[redacted]", text or "")[:300]


class DailyQuotaPaused(RuntimeError):
    """Groq refused the call for a daily limit. Resume tomorrow from the cache."""


class Quota:
    def __init__(self, path: Path, *, min_interval_s: float = 3.0) -> None:
        self.path = path
        self.min_interval_s = min_interval_s
        self._last = 0.0
        self.state = self._load()

    def _load(self) -> dict:
        if self.path.is_file():
            return json.loads(self.path.read_text(encoding="utf-8"))
        today = datetime.now(timezone.utc).date().isoformat()
        return {"date": today, "requests": 0, "tokens": 0, "paused": False, "pause_reason": ""}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.state, indent=2), encoding="utf-8")

    def roll_day(self) -> None:
        today = datetime.now(timezone.utc).date().isoformat()
        if self.state.get("date") != today:
            self.state = {"date": today, "requests": 0, "tokens": 0, "paused": False, "pause_reason": ""}
            self.save()

    def check_before(self) -> None:
        self.roll_day()
        if self.state.get("paused"):
            raise DailyQuotaPaused(self.state.get("pause_reason") or "paused")

    def wait_turn(self) -> None:
        elapsed = time.monotonic() - self._last
        if self._last and elapsed < self.min_interval_s:
            time.sleep(self.min_interval_s - elapsed)
        self._last = time.monotonic()

    def record(self, tokens: int) -> None:
        self.roll_day()
        self.state["requests"] = int(self.state.get("requests") or 0) + 1
        self.state["tokens"] = int(self.state.get("tokens") or 0) + int(tokens)
        self.state["paused"] = False
        self.save()

    def pause(self, reason: str) -> None:
        self.state["paused"] = True
        self.state["pause_reason"] = redact(reason)
        self.save()


def is_daily_limit(message: str) -> bool:
    text = (message or "").lower()
    if "429" not in text and "rate" not in text and "quota" not in text:
        return False
    return (
        "per day" in text
        or "daily" in text
        or "tokens per day" in text
        or "requests per day" in text
        or "tpd" in text
        or "rpd" in text
        or "exceeded your current quota" in text
    )


def is_rpm_limit(message: str) -> bool:
    text = (message or "").lower()
    if is_daily_limit(text):
        return False
    return "429" in text or "rate limit" in text or "too many requests" in text
