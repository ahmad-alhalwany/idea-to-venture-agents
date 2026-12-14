"""Anonymous guest users — JWT + expires_at; RLS via owner_id."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.db.models import User, UserRole
from app.db.session import MigrationsSessionLocal


def guest_email_for(guest_id: uuid.UUID) -> str:
    return f"guest-{guest_id.hex}@demo.local"


async def create_guest_user() -> tuple[User, str]:
    """
    Create an ephemeral owner user (is_guest=True).
    Returns (user, access_token). Uses migrator session so INSERT works
    without RLS vars (users table may not be RLS-restricted the same way).
    """
    settings = get_settings()
    guest_id = uuid.uuid4()
    expires = datetime.now(timezone.utc) + timedelta(days=settings.demo_guest_ttl_days)
    password = secrets.token_urlsafe(24)
    user = User(
        id=guest_id,
        email=guest_email_for(guest_id),
        hashed_password=hash_password(password),
        full_name="Demo Guest",
        role=UserRole.OWNER.value,
        is_guest=True,
        expires_at=expires,
        is_active=True,
    )
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            session.add(user)
            await session.flush()
            session.expunge(user)

    token = create_access_token(
        {
            "sub": str(user.id),
            "role": user.role,
            "guest": True,
        }
    )
    return user, token


async def get_guest_if_valid(user_id: uuid.UUID) -> User | None:
    async with MigrationsSessionLocal() as session:
        user = (
            await session.execute(
                select(User).where(
                    User.id == user_id,
                    User.is_guest == True,  # noqa: E712
                    User.is_active == True,  # noqa: E712
                    User.deleted_at == None,  # noqa: E711
                )
            )
        ).scalar_one_or_none()
        if user is None:
            return None
        if user.expires_at and user.expires_at < datetime.now(timezone.utc):
            return None
        session.expunge(user)
        return user
