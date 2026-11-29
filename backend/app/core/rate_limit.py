"""
Redis fixed-window rate limiting
================================
Priority #4 (Operations) + auth hardening:
يحدّ من محاولات brute-force على /auth/login دون تعطيل بقية الـ API.

التصميم:
- مفتاحان مستقلان: IP و username (email)
- fixed window: INCR + EXPIRE عند أول ضربة
- إذا Redis غير متاح: fail-open مع تحذير (التوفر المحلي) —
  في production يمكن جعل fail_closed=True
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

if TYPE_CHECKING:
    from redis.asyncio import Redis

logger = logging.getLogger(__name__)


def _client_ip(request: Request) -> str:
    # خلف proxy محلي نادر — نبدأ بـ direct client
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def _hit(redis: "Redis", key: str, *, limit: int, window_seconds: int) -> int:
    """Increment counter; set TTL on first hit. Returns current count."""
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, window_seconds)
    return int(count)


async def enforce_login_rate_limit(
    request: Request,
    username: str,
    *,
    fail_closed: bool | None = None,
) -> None:
    """
    يرفع 429 إذا تجاوزت IP أو email الحد ضمن النافذة.
    يُستدعى قبل التحقق من كلمة المرور حتى لا نُهدر bcrypt تحت الهجوم.
    """
    settings = get_settings()
    if fail_closed is None:
        fail_closed = settings.environment == "production"

    redis: Redis | None = getattr(request.app.state, "redis", None)
    if redis is None:
        logger.warning("login rate limit skipped: redis client not attached to app.state")
        if fail_closed:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiter unavailable",
            )
        return

    ip = _client_ip(request)
    user_key = (username or "").strip().lower() or "empty"
    window = settings.login_rate_limit_window_seconds

    try:
        ip_count = await _hit(
            redis,
            f"rl:login:ip:{ip}",
            limit=settings.login_rate_limit_ip,
            window_seconds=window,
        )
        user_count = await _hit(
            redis,
            f"rl:login:user:{user_key}",
            limit=settings.login_rate_limit_user,
            window_seconds=window,
        )
    except Exception as exc:
        logger.warning("login rate limit redis error (fail_%s): %s",
                       "closed" if fail_closed else "open", exc)
        if fail_closed:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiter unavailable",
            ) from exc
        return

    if ip_count > settings.login_rate_limit_ip or user_count > settings.login_rate_limit_user:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again later.",
            headers={"Retry-After": str(window)},
        )
