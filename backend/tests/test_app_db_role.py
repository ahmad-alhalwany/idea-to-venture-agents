"""
Assert runtime DB role is locked down (Priority #2).

DATABASE_URL يجب أن يكون app_user:
  rolsuper = false, rolbypassrls = false
ولا يملك تعطيل triggers على audit_logs.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.db.session import engine


pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def _fresh_pool():
    await engine.dispose()
    yield
    await engine.dispose()


@pytest.mark.asyncio
async def test_runtime_role_is_not_superuser_and_not_bypassrls():
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    """
                    SELECT current_user,
                           rolsuper,
                           rolbypassrls
                    FROM pg_roles
                    WHERE rolname = current_user
                    """
                )
            )
        ).mappings().one()

    assert row["current_user"] == "app_user"
    assert row["rolsuper"] is False
    assert row["rolbypassrls"] is False


@pytest.mark.asyncio
async def test_runtime_role_cannot_disable_audit_triggers():
    async with engine.connect() as conn:
        with pytest.raises(Exception) as exc_info:
            await conn.execute(
                text("ALTER TABLE audit_logs DISABLE TRIGGER ALL")
            )
            await conn.commit()

    msg = str(exc_info.value).lower()
    assert (
        "permission" in msg
        or "must be owner" in msg
        or "superuser" in msg
        or "insufficient" in msg
    )
