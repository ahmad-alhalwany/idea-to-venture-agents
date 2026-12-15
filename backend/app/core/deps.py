"""
FastAPI Dependencies
====================
الـ Dependencies هي functions تُحقن في كل endpoint تلقائياً.
فكرة: بدلاً من كتابة نفس كود التحقق من الـ JWT في كل endpoint،
نكتبه مرة واحدة هنا ونُضيفه كـ Depends().

get_current_user: يقرأ الـ JWT، يتحقق منه، يُنشئ RLSContext
get_reviewer_or_admin: يتحقق إضافياً أن الدور مناسب
"""

import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.db.models import Idea, User, UserRole
from app.db.session import RLSContext, get_anonymous_db

# OAuth2PasswordBearer: يستخرج الـ token من Authorization header تلقائياً
# tokenUrl: العنوان الذي يُصدر منه الـ token (للـ Swagger UI)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_anonymous_db)],
) -> User:
    """
    يُستدعى في كل protected endpoint.
    1. يستخرج الـ token من الـ Authorization header
    2. يتحقق من صحته وصلاحيته
    3. يجلب المستخدم من DB
    4. يتحقق أنه لا يزال active
    """
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        user_id: str = payload.get("sub")
        if not user_id:
            raise credentials_error
    except JWTError:
        raise credentials_error

    # نجلب المستخدم بدون RLS (get_anonymous_db) لأننا لا نعرف هويته بعد
    result = await db.execute(
        select(User).where(
            User.id == uuid.UUID(user_id),
            User.is_active == True,
            User.deleted_at == None,
        )
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise credentials_error
    return user


def get_rls_context(current_user: User) -> RLSContext:
    """يبني RLSContext من User object — يُستخدم لفتح DB session مع RLS."""
    return RLSContext(
        user_id=current_user.id,
        user_role=current_user.role,  # already a plain string from DB
        is_guest=bool(getattr(current_user, "is_guest", False)),
    )


# ── Role Guards ──────────────────────────────────────────────

def require_reviewer_or_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """
    Reviewer/admin OR demo guest (SoD relaxed later per-idea).
    Guests keep role=owner but is_guest=True.
    """
    if current_user.role in (UserRole.REVIEWER.value, UserRole.ADMIN.value):
        return current_user
    if getattr(current_user, "is_guest", False):
        return current_user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Reviewer or admin role required",
    )


def require_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """يرفض الـ request بـ 403 إذا لم يكن المستخدم admin."""
    if current_user.role != UserRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required",
        )
    return current_user


def assert_not_idea_owner(idea: Idea, user: User) -> None:
    """
    Separation of duties (SoD):
    حتى reviewer/admin لا يوافقون على فكرة يملكونها.

    Demo exception: guest may decide on their own non-example idea
    so a recruiter can exercise Approve / Send back / Override alone.
    """
    is_guest = bool(getattr(user, "is_guest", False))
    is_example = bool(getattr(idea, "is_example", False))
    if is_guest and idea.owner_id == user.id and not is_example:
        return
    if is_example:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Example ideas are read-only. Start your own idea to use approval gates.",
        )
    if idea.owner_id == user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Separation of duties: you cannot decide on your own idea",
        )


# ── Annotated shortcuts (أنظف في الـ endpoints) ─────────────
CurrentUser           = Annotated[User, Depends(get_current_user)]
ReviewerOrAdminUser   = Annotated[User, Depends(require_reviewer_or_admin)]
AdminUser             = Annotated[User, Depends(require_admin)]


# ── Token via Query Param (for SSE / EventSource) ────────────

async def get_user_from_token_string(token: str) -> User:
    """
    يتحقق من JWT token كـ plain string (وليس من Authorization header).

    لماذا نحتاجه؟
        EventSource في المتصفح لا يدعم custom headers.
        الحل القياسي: نمرر JWT كـ query param: ?token=...
        هذا أقل أماناً من Authorization header (يظهر في logs)
        لكنه المعيار المقبول لـ SSE.

        In production: نستخدم httpOnly session cookie بدلاً منه.
    """
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
    )
    try:
        payload = decode_access_token(token)
        user_id: str = payload.get("sub")
        if not user_id:
            raise credentials_error
    except JWTError:
        raise credentials_error

    from app.db.session import AsyncSessionLocal
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(User).where(
                User.id == uuid.UUID(user_id),
                User.is_active == True,
                User.deleted_at == None,
            )
        )
        user = result.scalar_one_or_none()
    if user is None:
        raise credentials_error
    return user
