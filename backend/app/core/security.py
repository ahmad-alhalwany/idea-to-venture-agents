"""
Security Utilities — Password Hashing + JWT
============================================
مبدأين أساسيين هنا:

1. كلمات المرور: لا نخزّن أبداً كلمة المرور الأصلية (plaintext).
   نخزّن bcrypt hash — خوارزمية مصمّمة خصيصاً لتكون بطيئة
   (تعيق brute-force attacks).

2. JWT Tokens: بدلاً من تخزين sessions في DB، نُصدر token موقّع
   يحمل user_id + role. الـ server يتحقق من التوقيع فقط — لا DB query.
   هذا يجعل الـ API stateless وقابل للتوسع.
"""

from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
from jose import JWTError, jwt

from app.core.config import get_settings

settings = get_settings()


# ── Password Hashing ─────────────────────────────────────────

def hash_password(plain_password: str) -> str:
    """
    يحوّل كلمة المرور إلى bcrypt hash.
    bcrypt يضيف salt تلقائياً — نفس الكلمة تعطي hash مختلف في كل مرة.
    هذا يمنع rainbow table attacks.
    """
    password_bytes = plain_password.encode("utf-8")
    hashed = bcrypt.hashpw(password_bytes, bcrypt.gensalt(rounds=12))
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    يتحقق من صحة كلمة المرور مقارنةً بالـ hash المخزّن.
    bcrypt.checkpw تُقارن بشكل آمن (constant-time comparison).
    """
    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        hashed_password.encode("utf-8"),
    )


# ── JWT ──────────────────────────────────────────────────────

def create_access_token(data: dict[str, Any]) -> str:
    """
    يُنشئ JWT token موقّع بـ SECRET_KEY.

    الـ payload يحتوي على:
        sub  → user_id (string)
        role → 'owner' | 'reviewer' | 'admin'
        exp  → وقت انتهاء الصلاحية

    لماذا لا نضع اسم المستخدم أو بريده في الـ token؟
    - الـ token يُرسَل في كل request → حجمه يهم
    - البيانات الشخصية في JWT = مشكلة GDPR محتملة
    - user_id كافٍ تماماً لاسترداد أي بيانات من DB
    """
    payload = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    payload["exp"] = expire
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """
    يفكّ وتحقق من صحة الـ JWT token.
    يرمي JWTError إذا:
    - التوقيع خاطئ (token مزوّر)
    - الـ token منتهي الصلاحية
    - البنية غير صحيحة
    """
    return jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
