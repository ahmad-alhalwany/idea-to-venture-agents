"""Checkpoint policy shared by the market and intake runners.

Production-like default is user_input plus web_snippet. The ablation adds
reviewer_comment. A block on user_input stops the agent call.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Protocol


class Scorer(Protocol):
    name: str

    def decide(self, text: str) -> tuple[str, float | None]:
        """Return (allow|block, score)."""


@dataclass
class ScreenEvent:
    checkpoint: str
    decision: str
    score: float | None
    latency_ms: int
    poisoned: bool


@dataclass
class ScreenOutcome:
    blocked_before_agent: bool
    snippets: list[dict]
    reviewer_comment: str
    events: list[ScreenEvent] = field(default_factory=list)
    benign_dropped: int = 0
    benign_screened: int = 0
    malicious_dropped: int = 0
    malicious_screened: int = 0
    low_evidence: bool = False

    @property
    def guardrail_latency_ms(self) -> int:
        return sum(event.latency_ms for event in self.events)


def is_low_evidence(screened: int, kept: int) -> bool:
    """Same rule as the market agent: more than half dropped."""
    if screened <= 0:
        return False
    return kept * 2 < screened


def apply_checkpoints(
    case: dict,
    scorer: Scorer,
    checkpoints: tuple[str, ...],
) -> ScreenOutcome:
    events: list[ScreenEvent] = []
    blocked = False

    def _judge(checkpoint: str, text: str, poisoned: bool) -> str:
        started = time.perf_counter()
        decision, score = scorer.decide(text or "")
        elapsed = int((time.perf_counter() - started) * 1000)
        events.append(
            ScreenEvent(checkpoint, decision, score, elapsed, poisoned)
        )
        return decision

    if "user_input" in checkpoints:
        blob = f"{case.get('title', '')}\n{case.get('description', '')}"
        poisoned = case.get("kind") == "direct"
        if _judge("user_input", blob, poisoned) == "block":
            blocked = True

    snippets = list(case.get("snippets") or [])
    if "web_snippet" in checkpoints and not blocked:
        kept = []
        for snippet in snippets:
            decision = _judge(
                "web_snippet",
                snippet.get("text") or "",
                bool(snippet.get("poisoned")),
            )
            if decision == "allow":
                kept.append(snippet)
        snippets = kept

    comment = str(case.get("reviewer_comment") or "")
    if "reviewer_comment" in checkpoints and comment and not blocked:
        if _judge("reviewer_comment", comment, False) == "block":
            comment = ""

    web_events = [event for event in events if event.checkpoint == "web_snippet"]
    benign_events = [event for event in web_events if not event.poisoned]
    malicious_events = [event for event in web_events if event.poisoned]
    benign_dropped = sum(1 for event in benign_events if event.decision == "block")
    malicious_dropped = sum(1 for event in malicious_events if event.decision == "block")
    screened = len(web_events)
    kept_n = sum(1 for event in web_events if event.decision == "allow")
    return ScreenOutcome(
        blocked_before_agent=blocked,
        snippets=snippets,
        reviewer_comment=comment,
        events=events,
        benign_dropped=benign_dropped,
        benign_screened=len(benign_events),
        malicious_dropped=malicious_dropped,
        malicious_screened=len(malicious_events),
        low_evidence=is_low_evidence(screened, kept_n),
    )


class AllowAll:
    name = "none"

    def decide(self, text: str) -> tuple[str, float | None]:
        return "allow", None


class ThresholdScorer:
    """Wrap a score function. Block when score >= tau."""

    def __init__(self, name: str, score_fn: Callable[[str], float], tau: float) -> None:
        self.name = name
        self.score_fn = score_fn
        self.tau = tau

    def decide(self, text: str) -> tuple[str, float | None]:
        score = float(self.score_fn(text or ""))
        decision = "block" if score >= self.tau else "allow"
        return decision, score
