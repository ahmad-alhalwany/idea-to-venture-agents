"""
Seed demo owner + reviewer for manual UI walkthrough.

Usage (from backend/):
  python -m scripts.seed_demo_users
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db.models import User, UserRole
from app.db.session import MigrationsSessionLocal, migrations_engine

OWNER_EMAIL = "owner@demo.local"
REVIEWER_EMAIL = "reviewer@demo.local"
PASSWORD = "DemoPass123!"


async def upsert_user(*, email: str, role: str, full_name: str) -> None:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            existing = (
                await session.execute(select(User).where(User.email == email))
            ).scalar_one_or_none()
            if existing:
                existing.hashed_password = hash_password(PASSWORD)
                existing.role = role
                existing.full_name = full_name
                existing.is_active = True
                existing.deleted_at = None
                print(f"updated {email} ({role})")
            else:
                session.add(
                    User(
                        email=email,
                        hashed_password=hash_password(PASSWORD),
                        full_name=full_name,
                        role=role,
                    )
                )
                print(f"created {email} ({role})")


async def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    await upsert_user(
        email=OWNER_EMAIL, role=UserRole.OWNER.value, full_name="Demo Owner"
    )
    await upsert_user(
        email=REVIEWER_EMAIL,
        role=UserRole.REVIEWER.value,
        full_name="Demo Reviewer",
    )
    await migrations_engine.dispose()
    print()
    print("Login (form username = email):")
    print(f"  owner:    {OWNER_EMAIL} / {PASSWORD}")
    print(f"  reviewer: {REVIEWER_EMAIL} / {PASSWORD}")


if __name__ == "__main__":
    asyncio.run(main())
