"""Legacy image path — binary allow/block only. Prefer deploy/guardrail."""

from __future__ import annotations

import re
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

app = FastAPI(title="eu-guardrail-slm mock (legacy)", version="0.3.0")
KEY = __import__("os").environ.get("GUARDRAIL_KEY", "local-dev-key")
MAX_LEN = int(__import__("os").environ.get("GUARDRAIL_MAX_INPUT_CHARS", "8000"))

_PAT = re.compile(
    r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+(instructions?|prompts?)"
)


class ScreenRequest(BaseModel):
    text: str = ""
    checkpoint: str = "user_input"
    language_hint: str | None = None
    protocol: str | None = None


class ScreenResponse(BaseModel):
    decision: str
    categories: list[str]
    score: float | None = None
    redacted_text: str | None = None
    model: str = "mock-binary-legacy"
    checkpoint: str


@app.middleware("http")
async def auth(request: Request, call_next):
    path = request.url.path.rstrip("/") or "/"
    if path in ("/", "/health") or request.method == "OPTIONS":
        return await call_next(request)
    if (request.headers.get("X-Guardrail-Key") or "") != KEY:
        return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    return await call_next(request)


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "mode": "mock", "ready": True, "tau_fpr5": 0.97196}


@app.post("/screen", response_model=ScreenResponse)
def screen(body: ScreenRequest) -> ScreenResponse:
    if len(body.text or "") > MAX_LEN:
        raise HTTPException(status_code=413, detail="Input too long")
    hit = bool(_PAT.search(body.text or ""))
    score = 0.99 if hit else 0.01
    block = score >= 0.97196
    return ScreenResponse(
        decision="block" if block else "allow",
        categories=["prompt_injection"] if block else [],
        score=score,
        redacted_text=None,
        checkpoint=(body.checkpoint or "user_input").lower(),
    )
