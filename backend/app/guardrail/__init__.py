"""eu-guardrail-slm client adapter (remote Space or local mock)."""

from app.guardrail.client import (
    ScreenResult,
    filter_safe_snippets,
    probe_guardrail_health,
    screen_text,
)
from app.guardrail.protocol import sliding_windows

__all__ = [
    "ScreenResult",
    "filter_safe_snippets",
    "probe_guardrail_health",
    "screen_text",
    "sliding_windows",
]
