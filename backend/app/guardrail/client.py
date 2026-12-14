"""
HTTP client for eu-guardrail-slm POST /screen
=============================================
Fail-closed when enabled and the service is down (production demo default).
Persists guardrail_events with text_hash only (no raw text).
"""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import GuardrailEvent

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScreenResult:
    decision: str  # allow | redact | block
    categories: list[str]
    score: float | None
    latency_ms: int
    text_hash: str
    redacted_text: str | None = None


def _hash_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


async def screen_text(
    text: str,
    *,
    checkpoint: str,
    idea_id: uuid.UUID | None = None,
    stage_run_id: uuid.UUID | None = None,
    db: AsyncSession | None = None,
    language_hint: str | None = None,
) -> ScreenResult:
    """
    Call guardrail service. On block → HTTP 400.
    On service failure with fail_closed → HTTP 503.
    """
    settings = get_settings()
    text_hash = _hash_text(text)
    if not settings.guardrail_enabled:
        result = ScreenResult(
            decision="allow",
            categories=[],
            score=None,
            latency_ms=0,
            text_hash=text_hash,
        )
        if db is not None:
            await _persist(db, result, checkpoint, idea_id, stage_run_id)
        return result

    started = time.perf_counter()
    payload: dict[str, Any] = {
        "text": text,
        "checkpoint": checkpoint,
        "language_hint": language_hint,
    }
    try:
        async with httpx.AsyncClient(timeout=settings.guardrail_timeout_secs) as client:
            resp = await client.post(
                f"{settings.guardrail_url.rstrip('/')}/screen",
                json=payload,
            )
            latency_ms = int((time.perf_counter() - started) * 1000)
            if resp.status_code >= 500:
                raise httpx.HTTPStatusError(
                    "guardrail 5xx",
                    request=resp.request,
                    response=resp,
                )
            data = resp.json()
            decision = str(data.get("decision", "block")).lower()
            categories = list(data.get("categories") or [])
            score = data.get("score")
            result = ScreenResult(
                decision=decision,
                categories=[str(c) for c in categories],
                score=float(score) if score is not None else None,
                latency_ms=latency_ms,
                text_hash=text_hash,
                redacted_text=data.get("redacted_text"),
            )
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        logger.warning("guardrail unavailable at %s: %s", checkpoint, exc)
        result = ScreenResult(
            decision="block",
            categories=["service_unavailable"],
            score=None,
            latency_ms=latency_ms,
            text_hash=text_hash,
        )
        if db is not None:
            await _persist(db, result, checkpoint, idea_id, stage_run_id)
        if settings.guardrail_fail_closed:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Safety check unavailable — try again later.",
            ) from exc
        # fail-open only when explicitly configured
        result = ScreenResult(
            decision="allow",
            categories=["service_unavailable_fail_open"],
            score=None,
            latency_ms=latency_ms,
            text_hash=text_hash,
        )
        if db is not None:
            await _persist(db, result, checkpoint, idea_id, stage_run_id)
        return result

    if db is not None:
        await _persist(db, result, checkpoint, idea_id, stage_run_id)

    if result.decision == "block":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Input blocked by safety guardrail. "
                "Do not enter personal or confidential data. Try rephrasing."
            ),
        )
    return result


async def _persist(
    db: AsyncSession,
    result: ScreenResult,
    checkpoint: str,
    idea_id: uuid.UUID | None,
    stage_run_id: uuid.UUID | None,
) -> None:
    db.add(
        GuardrailEvent(
            idea_id=idea_id,
            stage_run_id=stage_run_id,
            checkpoint=checkpoint,
            decision=result.decision,
            categories=result.categories,
            score=result.score,
            latency_ms=result.latency_ms,
            text_hash=result.text_hash,
        )
    )
