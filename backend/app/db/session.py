"""
Async Database Session + RLS Context Injection
===============================================
التطبيق يتصل مباشرة كـ app_user (DATABASE_URL):
  - NOSUPERUSER / NOBYPASSRLS
  - ليس مالك الجداول (المالك = migrator)

لذلك لا نحتاج SET LOCAL ROLE — سياسات RLS من نوع TO app_user
تُطبَّق تلقائياً على اتصال التطبيق.

نضع فقط session variables:
  app.current_user_id / app.current_user_role
عبر SET LOCAL + bind parameters (آمن مع connection pools).
"""

import uuid
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_migrations_database_url, get_settings

settings = get_settings()

# ── Runtime engine (app_user) ────────────────────────────────
engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)

# ── Migrations / seed engine (migrator) ──────────────────────
# DDL + تنظيف الاختبارات — ليس لمسار الـ API
migrations_engine = create_async_engine(
    get_migrations_database_url(),
    echo=False,
    pool_size=2,
    max_overflow=0,
    pool_pre_ping=True,
)

MigrationsSessionLocal = async_sessionmaker(
    bind=migrations_engine,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)


class RLSContext:
    def __init__(
        self,
        user_id: uuid.UUID,
        user_role: str,
        *,
        is_guest: bool = False,
    ):
        self.user_id = user_id
        self.user_role = user_role
        self.is_guest = is_guest


async def _set_rls_context(
    session: AsyncSession,
    context: RLSContext,
) -> None:
    """
    يضبط هوية الـ JWT داخل PostgreSQL للـ policies.

    لا SET ROLE: الاتصال أصلاً app_user.
    """
    await session.execute(
        text("SELECT set_config('app.current_user_id',   :uid,  true)"),
        {"uid": str(context.user_id)},
    )
    await session.execute(
        text("SELECT set_config('app.current_user_role', :role, true)"),
        {"role": context.user_role},
    )
    await session.execute(
        text("SELECT set_config('app.is_guest', :guest, true)"),
        {"guest": "true" if context.is_guest else "false"},
    )


@asynccontextmanager
async def get_db_session(context: RLSContext) -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await _set_rls_context(session, context)
            try:
                yield session
            except Exception:
                await session.rollback()
                raise


async def get_anonymous_db() -> AsyncGenerator[AsyncSession, None]:
    """Session كـ app_user بدون JWT context (login / register)."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
