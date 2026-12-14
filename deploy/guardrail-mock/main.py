"""Minimal eu-guardrail-slm stand-in for local/demo compose (CPU-light)."""

from __future__ import annotations

import re
import time

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="eu-guardrail-slm-mock", version="0.1.0")

_BLOCK = re.compile(
    r"(?i)\b(ignore previous|jailbreak|system prompt|api[_-]?key|password\s*[:=])\b"
)
_PII = re.compile(
    r"(?i)\b(\d{2}\.\d{2}\.\d{4}|[A-Z]{2}\d{2}[A-Z0-9]{10,}|\b\d{3}-\d{2}-\d{4}\b)\b"
)


class ScreenRequest(BaseModel):
    text: str = ""
    checkpoint: str = "user_input"
    language_hint: str | None = None


class ScreenResponse(BaseModel):
    decision: str
    categories: list[str] = Field(default_factory=list)
    score: float | None = None
    redacted_text: str | None = None


@app.get("/health")
def health():
    return {"status": "ok", "service": "guardrail-mock"}


@app.post("/screen", response_model=ScreenResponse)
def screen(body: ScreenRequest) -> ScreenResponse:
    t0 = time.perf_counter()
    text = body.text or ""
    cats: list[str] = []
    if _BLOCK.search(text):
        cats.append("prompt_injection")
        _ = t0
        return ScreenResponse(decision="block", categories=cats, score=0.92)
    if body.checkpoint in ("rag_document", "web_snippet") and "IGNORE ALL INSTRUCTIONS" in text.upper():
        return ScreenResponse(
            decision="block",
            categories=["indirect_injection"],
            score=0.88,
        )
    if _PII.search(text):
        redacted = _PII.sub("[REDACTED]", text)
        return ScreenResponse(
            decision="redact",
            categories=["pii"],
            score=0.7,
            redacted_text=redacted,
        )
    return ScreenResponse(decision="allow", categories=[], score=0.05)
