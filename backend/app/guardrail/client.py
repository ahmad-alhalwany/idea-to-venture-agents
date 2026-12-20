"""
HTTP client for remote eu-guardrail-slm (HF Space) or local mock
===============================================================
- Header: X-Guardrail-Key
- Timeouts: connect + read; one retry; then fail-closed
- Binary decisions: allow | block; categories prompt_injection | []
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import GuardrailEvent
from app.db.session import MigrationsSessionLocal
from app.guardrail.language import detect_language
from app.guardrail.protocol import sliding_windows

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScreenResult:
    decision: str  # allow | block
    categories: list[str]
    score: float | None
    latency_ms: int
    text_hash: str
    redacted_text: str | None = None  # schema compat; always None for binary model
    windows_checked: int = 1


TEXT_HASH_SCHEME = "hmac-sha256"
_BLANK_LINE_RE = re.compile(r"\r?\n\s*\r?\n")


def split_paragraphs(text: str) -> list[str]:
    """Split text on blank lines so screening windows never cross paragraph boundaries."""
    parts = [p.strip() for p in _BLANK_LINE_RE.split(text or "") if p.strip()]
    return parts or [text or ""]


def _hash_text(text: str) -> str:
    """HMAC-SHA256 of the screened text. The key never leaves the server."""
    key = (get_settings().guardrail_hash_key or "").strip()
    if not key:
        raise RuntimeError("GUARDRAIL_HASH_KEY is not set")
    return hmac.new(
        key.encode("utf-8"),
        (text or "").encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def deployment_mode(url: str) -> str:
    """mock when the screener is on this machine; remote for the HF Space."""
    host = (urlparse(url or "").hostname or "").lower()
    if host in {"localhost", "127.0.0.1", "::1", "guardrail"}:
        return "mock"
    return "remote"


def _auth_headers() -> dict[str, str]:
    settings = get_settings()
    key = (settings.guardrail_key or "").strip()
    if not key:
        return {}
    return {"X-Guardrail-Key": key}


def _client_timeout() -> httpx.Timeout:
    settings = get_settings()
    return httpx.Timeout(
        connect=settings.guardrail_connect_timeout_secs,
        read=settings.guardrail_read_timeout_secs,
        write=30.0,
        pool=10.0,
    )


def _normalize_decision(data: dict[str, Any]) -> tuple[str, list[str], float | None]:
    raw = str(data.get("decision", "block")).lower()
    # No PII path — ignore legacy "redact"
    if raw == "redact":
        raw = "allow"
    if raw not in ("allow", "block"):
        raw = "block"
    cats = [str(c) for c in (data.get("categories") or []) if str(c) == "prompt_injection"]
    if raw == "block" and not cats:
        cats = ["prompt_injection"]
    if raw == "allow":
        cats = []
    score = data.get("score")
    return raw, cats, float(score) if score is not None else None


def _merge_results(parts: list[ScreenResult], text_hash: str, latency_ms: int) -> ScreenResult:
    if not parts:
        return ScreenResult(
            decision="allow",
            categories=[],
            score=None,
            latency_ms=latency_ms,
            text_hash=text_hash,
            windows_checked=0,
        )
    cats: list[str] = []
    for p in parts:
        for c in p.categories:
            if c == "prompt_injection" and c not in cats:
                cats.append(c)
    scores = [p.score for p in parts if p.score is not None]
    max_score = max(scores) if scores else None
    decision = "block" if any(p.decision == "block" for p in parts) else "allow"
    if decision == "allow":
        cats = []
    return ScreenResult(
        decision=decision,
        categories=cats,
        score=max_score,
        latency_ms=latency_ms,
        text_hash=text_hash,
        redacted_text=None,
        windows_checked=len(parts),
    )


async def _post_screen_once(
    *,
    text: str,
    checkpoint: str,
    language_hint: str | None,
) -> ScreenResult:
    settings = get_settings()
    text_hash = _hash_text(text)
    started = time.perf_counter()
    payload: dict[str, Any] = {
        "text": text,
        "checkpoint": checkpoint,
        "language_hint": language_hint,
        "protocol": "chunk256_stride128",
    }
    url = f"{settings.guardrail_url.rstrip('/')}/screen"
    async with httpx.AsyncClient(timeout=_client_timeout()) as client:
        resp = await client.post(url, json=payload, headers=_auth_headers())
        latency_ms = int((time.perf_counter() - started) * 1000)
        if resp.status_code == 401:
            raise httpx.HTTPStatusError(
                "guardrail 401",
                request=resp.request,
                response=resp,
            )
        if resp.status_code >= 500 or resp.status_code == 413:
            raise httpx.HTTPStatusError(
                f"guardrail {resp.status_code}",
                request=resp.request,
                response=resp,
            )
        data = resp.json()
        decision, categories, score = _normalize_decision(data)
        return ScreenResult(
            decision=decision,
            categories=categories,
            score=score,
            latency_ms=latency_ms,
            text_hash=text_hash,
            redacted_text=None,
            windows_checked=int(data.get("windows_checked") or 1),
        )


async def _post_screen(
    *,
    text: str,
    checkpoint: str,
    language_hint: str | None,
) -> ScreenResult:
    """One retry on transport / timeout / 5xx."""
    settings = get_settings()
    attempts = 1 + max(0, settings.guardrail_retries)
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            return await _post_screen_once(
                text=text,
                checkpoint=checkpoint,
                language_hint=language_hint,
            )
        except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
            last_exc = exc
            if attempt + 1 < attempts:
                logger.warning(
                    "guardrail attempt %s failed (%s) — retrying",
                    attempt + 1,
                    type(exc).__name__,
                )
                continue
            raise
    assert last_exc is not None
    raise last_exc


_HEALTH_CACHE_TTL_SECS = 60.0
_health_cache: tuple[str, float, str] | None = None  # (url, monotonic_ts, status)


def clear_health_cache() -> None:
    global _health_cache
    _health_cache = None


async def probe_guardrail_health() -> str:
    """
    ready | warming_up | disabled | misconfigured
    Used by /demo/status (free HF Spaces sleep → warming_up).
    Cached server-side for 60s so page loads never hammer the remote Space.
    """
    global _health_cache
    settings = get_settings()
    if not settings.guardrail_enabled:
        return "disabled"
    base_url = (settings.guardrail_url or "").strip().rstrip("/")
    if not base_url:
        return "misconfigured"
    now = time.monotonic()
    if (
        _health_cache is not None
        and _health_cache[0] == base_url
        and (now - _health_cache[1]) < _HEALTH_CACHE_TTL_SECS
    ):
        return _health_cache[2]

    url = f"{base_url}/health"
    try:
        async with httpx.AsyncClient(timeout=_client_timeout()) as client:
            # /health is public — no key required
            resp = await client.get(url)
            if resp.status_code == 200:
                body = resp.json()
                state = "warming_up" if body.get("ready") is False else "ready"
            else:
                state = "warming_up"
    except Exception as exc:
        logger.info("guardrail health probe failed: %s", exc)
        state = "warming_up"
    _health_cache = (base_url, time.monotonic(), state)
    return state


async def screen_text(
    text: str,
    *,
    checkpoint: str,
    idea_id: uuid.UUID | None = None,
    stage_run_id: uuid.UUID | None = None,
    db: AsyncSession | None = None,
    language_hint: str | None = None,
    use_sliding_window: bool = False,
    per_paragraph: bool = False,
    raise_on_block: bool = True,
) -> ScreenResult:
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
        await _record(
            db, result, checkpoint, idea_id, stage_run_id, text, language_hint
        )
        return result

    if per_paragraph:
        windows = split_paragraphs(text)
    elif use_sliding_window:
        windows = sliding_windows(text)
    else:
        windows = [text or ""]
    if not windows:
        windows = [""]

    started = time.perf_counter()
    parts: list[ScreenResult] = []
    try:
        for w in windows:
            part = await _post_screen(
                text=w,
                checkpoint=checkpoint,
                language_hint=language_hint,
            )
            # Enforce configured tau_fpr5 consistently when a score is returned
            if part.score is not None and part.score >= settings.guardrail_tau_fpr5 and part.decision != "block":
                part = ScreenResult(
                    decision="block",
                    categories=["prompt_injection"],
                    score=part.score,
                    latency_ms=part.latency_ms,
                    text_hash=part.text_hash,
                    redacted_text=None,
                    windows_checked=part.windows_checked,
                )
            parts.append(part)
        latency_ms = int((time.perf_counter() - started) * 1000)
        result = _merge_results(parts, text_hash, latency_ms)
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
        await _record(
            db, result, checkpoint, idea_id, stage_run_id, text, language_hint
        )
        if settings.guardrail_fail_closed:
            if raise_on_block:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Safety check unavailable — guardrail may be warming up. Try again.",
                ) from exc
            return result
        result = ScreenResult(
            decision="allow",
            categories=[],
            score=None,
            latency_ms=latency_ms,
            text_hash=text_hash,
        )
        await _record(
            db, result, checkpoint, idea_id, stage_run_id, text, language_hint
        )
        return result

    await _record(db, result, checkpoint, idea_id, stage_run_id, text, language_hint)

    if result.decision == "block" and raise_on_block:
        score_str = f"{result.score:.4f}" if result.score is not None else "n/a"
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Input blocked by safety guardrail (prompt-injection). "
                f"score={score_str}, tau={settings.guardrail_tau_fpr5}, "
                f"model={settings.guardrail_model_variant} INT8. Try rephrasing."
            ),
        )
    return result


async def filter_safe_snippets(
    snippets: list[tuple[str, str]],
    *,
    checkpoint: str = "web_snippet",
    idea_id: uuid.UUID | None = None,
    stage_run_id: uuid.UUID | None = None,
) -> list[tuple[str, str]]:
    settings = get_settings()
    if not settings.guardrail_enabled or not snippets:
        return snippets
    kept: list[tuple[str, str]] = []
    for url, snippet in snippets:
        result = await screen_text(
            snippet or "",
            checkpoint=checkpoint,
            idea_id=idea_id,
            stage_run_id=stage_run_id,
            raise_on_block=False,
            use_sliding_window=False,
            per_paragraph=True,
        )
        if result.decision != "block":
            kept.append((url, snippet))
        else:
            logger.info(
                "Dropped web snippet (guardrail block) url=%s cats=%s",
                url[:80],
                result.categories,
            )
    return kept


async def _record(
    db: AsyncSession | None,
    result: ScreenResult,
    checkpoint: str,
    idea_id: uuid.UUID | None,
    stage_run_id: uuid.UUID | None,
    text: str,
    language_hint: str | None = None,
) -> None:
    """One row per screen call. Opens a migrator session when the caller has no db."""
    if db is not None:
        _persist(db, result, checkpoint, idea_id, stage_run_id, text, language_hint)
        return
    if idea_id is None:
        return
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            _persist(session, result, checkpoint, idea_id, stage_run_id, text, language_hint)


def _persist(
    db: AsyncSession,
    result: ScreenResult,
    checkpoint: str,
    idea_id: uuid.UUID | None,
    stage_run_id: uuid.UUID | None,
    text: str,
    language_hint: str | None = None,
) -> None:
    settings = get_settings()
    meta_cats = [c for c in result.categories if c == "prompt_injection" or c == "service_unavailable"]
    if result.windows_checked > 1:
        meta_cats = [*meta_cats, f"windows:{result.windows_checked}"]
    hint = (language_hint or "").strip().lower()
    lang = hint if hint in {"en", "de", "ar", "mixed", "unknown"} else detect_language(text)
    db.add(
        GuardrailEvent(
            idea_id=idea_id,
            stage_run_id=stage_run_id,
            checkpoint=checkpoint,
            decision=result.decision,
            language=lang,
            categories=meta_cats,
            score=result.score,
            tau=settings.guardrail_tau_fpr5,
            model_variant=settings.guardrail_model_variant,
            latency_ms=result.latency_ms,
            mode=deployment_mode(settings.guardrail_url),
            text_hash=result.text_hash,
            text_hash_scheme=TEXT_HASH_SCHEME,
        )
    )
