"""Demo run caps (Redis) + Turnstile + kill switch."""

from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

import httpx
from fastapi import HTTPException, Request, status

from app.core.config import get_settings

if TYPE_CHECKING:
    from redis.asyncio import Redis
    import uuid

logger = logging.getLogger(__name__)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def _hit(redis: "Redis", key: str, *, window_seconds: int) -> int:
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, window_seconds)
    return int(count)


def demo_runs_allowed() -> bool:
    return bool(get_settings().demo_runs_enabled)


async def check_global_cap(request: Request) -> bool:
    """
    Returns True if a new guest run is allowed under the global daily cap.
    Does not increment — call consume_run_quota after Turnstile passes.
    """
    settings = get_settings()
    if not settings.demo_runs_enabled:
        return False
    redis: Redis | None = getattr(request.app.state, "redis", None)
    if redis is None:
        return settings.environment != "production"
    key = f"demo:global:runs:{date.today().isoformat()}"
    try:
        raw = await redis.get(key)
        used = int(raw or 0)
        return used < settings.demo_global_runs_per_day
    except Exception as exc:
        logger.warning("global cap check failed: %s", exc)
        return settings.environment != "production"


async def check_guest_cap(request: Request, guest_id: "uuid.UUID") -> bool:
    settings = get_settings()
    if not settings.demo_runs_enabled:
        return False
    redis: Redis | None = getattr(request.app.state, "redis", None)
    if redis is None:
        return settings.environment != "production"
    ip = _client_ip(request)
    key = f"demo:guest:{guest_id}:{ip}:{date.today().isoformat()}"
    try:
        raw = await redis.get(key)
        used = int(raw or 0)
        return used < settings.demo_guest_runs_per_day
    except Exception as exc:
        logger.warning("guest cap check failed: %s", exc)
        return settings.environment != "production"


async def consume_run_quota(request: Request, guest_id: "uuid.UUID") -> None:
    """Increment guest+IP and global counters; raise 429 if either cap hit."""
    settings = get_settings()
    if not settings.demo_runs_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demo runs are temporarily disabled. Browse the example ideas instead.",
            headers={"X-Demo-Mode": "examples-only"},
        )

    redis: Redis | None = getattr(request.app.state, "redis", None)
    if redis is None:
        if settings.environment == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiter unavailable",
            )
        return

    ip = _client_ip(request)
    day = date.today().isoformat()
    # ~end of UTC day
    ttl = 86400
    guest_key = f"demo:guest:{guest_id}:{ip}:{day}"
    global_key = f"demo:global:runs:{day}"

    try:
        g = await _hit(redis, guest_key, window_seconds=ttl)
        if g > settings.demo_guest_runs_per_day:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Guest limit reached ({settings.demo_guest_runs_per_day}/day). "
                    "Browse the pre-computed examples — no LLM needed."
                ),
                headers={"X-Demo-Mode": "examples-only"},
            )
        total = await _hit(redis, global_key, window_seconds=ttl)
        if total > settings.demo_global_runs_per_day:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    "Daily demo capacity reached. "
                    "Please explore the example runs — they show the full pipeline offline."
                ),
                headers={"X-Demo-Mode": "examples-only"},
            )
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("consume_run_quota failed: %s", exc)
        if settings.environment == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiter unavailable",
            )


async def consume_guest_session_quota(request: Request) -> None:
    """Limit anonymous session creation per IP. 429 above the hourly cap."""
    settings = get_settings()
    limit = settings.demo_guest_sessions_per_hour
    redis: Redis | None = getattr(request.app.state, "redis", None)
    if redis is None:
        if settings.environment == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiter unavailable",
            )
        return

    ip = _client_ip(request)
    key = f"demo:guest-session:{ip}"
    try:
        count = await _hit(redis, key, window_seconds=3600)
    except Exception as exc:
        logger.warning("guest session cap failed: %s", exc)
        if settings.environment == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiter unavailable",
            ) from exc
        return
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Too many guest sessions from this network ({limit}/hour). "
                "Wait and try again, or open an example idea you already have."
            ),
        )


async def consume_false_positive_quota(request: Request, user_id: "uuid.UUID") -> None:
    """Cap false-positive reports per user. Stores no text."""
    settings = get_settings()
    limit = settings.demo_fp_reports_per_hour
    redis: Redis | None = getattr(request.app.state, "redis", None)
    if redis is None:
        if settings.environment == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiter unavailable",
            )
        return
    key = f"demo:fp:{user_id}"
    try:
        count = await _hit(redis, key, window_seconds=3600)
    except Exception as exc:
        logger.warning("false-positive cap failed: %s", exc)
        if settings.environment == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiter unavailable",
            ) from exc
        return
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many false-positive reports ({limit}/hour). Try again later.",
        )


async def verify_turnstile(request: Request, token: str | None) -> None:
    """Cloudflare Turnstile — skipped when secret empty (local/dev)."""
    settings = get_settings()
    secret = (settings.demo_turnstile_secret_key or "").strip()
    if not secret:
        return
    if not (token or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Turnstile token required",
        )
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                "https://challenges.cloudflare.com/turnstile/v0/siteverify",
                data={
                    "secret": secret,
                    "response": token,
                    "remoteip": _client_ip(request),
                },
            )
            data = resp.json()
    except Exception as exc:
        logger.warning("Turnstile verify error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Bot check unavailable — try again later",
        ) from exc
    if not data.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Turnstile verification failed",
        )


def enforce_idea_length(title: str, description: str) -> None:
    settings = get_settings()
    n = len(title or "") + len(description or "")
    if n > settings.demo_max_idea_chars:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Idea text exceeds {settings.demo_max_idea_chars} characters",
        )
