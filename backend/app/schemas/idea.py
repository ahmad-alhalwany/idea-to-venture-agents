"""
Pydantic Schemas for Ideas
===========================
نستخدم Schema منفصل عن الـ DB Model لسببين:
1. الـ Model يعكس بنية DB — الـ Schema يعكس ما نعرضه للـ client
2. نتحكم بالضبط في ما يدخل (IdeaCreate) وما يخرج (IdeaResponse)
"""

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class IdeaCreate(BaseModel):
    """ما يرسله المستخدم لإنشاء فكرة جديدة."""
    title: str = Field(..., min_length=5, max_length=500,
                       description="عنوان الفكرة")
    description: str = Field(..., min_length=20,
                             description="وصف مفصّل للفكرة")
    turnstile_token: Optional[str] = Field(
        default=None,
        description="Cloudflare Turnstile token (required when site key configured)",
    )


class IdeaResponse(BaseModel):
    """ما نُعيده للـ client — بدون بيانات حساسة."""
    id:            uuid.UUID
    owner_id:      uuid.UUID
    title:         str
    description:   str
    current_stage: str
    is_example:    bool = False
    created_at:    datetime
    updated_at:    Optional[datetime]

    model_config = {"from_attributes": True}


class IdeaListResponse(BaseModel):
    """قائمة أفكار + pagination metadata."""
    items: list[IdeaResponse]
    total: int
