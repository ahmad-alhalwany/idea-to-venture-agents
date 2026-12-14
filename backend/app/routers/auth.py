"""
Auth Router — Register + Login
================================
endpoints:
    POST /auth/register → إنشاء مستخدم جديد
    POST /auth/login    → يرد بـ JWT token
    GET  /auth/me       → بيانات المستخدم الحالي (محمي)
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser
from app.core.rate_limit import enforce_login_rate_limit
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import User, UserRole
from app.db.session import get_anonymous_db

router = APIRouter(prefix="/auth", tags=["auth"])


# ── Schemas (Pydantic) ───────────────────────────────────────

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    full_name: str
    role: UserRole = UserRole.OWNER   # default: owner


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_guest: bool = False

    model_config = {"from_attributes": True}


# ── Endpoints ────────────────────────────────────────────────

@router.post("/register", response_model=UserResponse, status_code=201)
async def register(
    body: RegisterRequest,
    db: Annotated[AsyncSession, Depends(get_anonymous_db)],
):
    """
    إنشاء مستخدم جديد.
    في production: يجب أن يكون هذا محمياً (admin فقط أو invite-only).
    الآن: مفتوح للتطوير.
    """
    # تحقق أن الـ email غير موجود
    existing = await db.execute(
        select(User).where(User.email == body.email)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    user = User(
        email=body.email,
        hashed_password=hash_password(body.password),
        full_name=body.full_name,
        role=body.role.value,  # نمرر string وليس enum object
    )
    db.add(user)
    await db.flush()   # يضع الـ id بدون commit بعد
    return user


@router.post("/login", response_model=TokenResponse)
async def login(
    request: Request,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[AsyncSession, Depends(get_anonymous_db)],
):
    """
    OAuth2 Password Flow — يرد بـ JWT token.
    OAuth2PasswordRequestForm تتوقع form-data: username + password
    (username = email في حالتنا).

    Rate limit (Redis): قبل bcrypt — يحمي من brute-force على IP و email.
    """
    await enforce_login_rate_limit(request, form.username)

    result = await db.execute(
        select(User).where(
            User.email == form.username,
            User.is_active == True,
            User.deleted_at == None,
        )
    )
    user = result.scalar_one_or_none()

    # نفس رسالة الخطأ للحالتين: لا نكشف هل الـ email موجود أم لا
    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(
        data={"sub": str(user.id), "role": user.role}  # role is already a string
    )
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: CurrentUser):
    """يُرجع بيانات المستخدم المتّصل حالياً."""
    return current_user
