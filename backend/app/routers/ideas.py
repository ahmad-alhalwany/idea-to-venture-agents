"""
Ideas Router
============
CRUD endpoints للأفكار.

الـ RLS في PostgreSQL تضمن:
- الـ owner يرى أفكاره فقط
- الـ reviewer / admin يرى كل الأفكار
- أي authenticated يرى is_example=true
بدون أي if/else في الكود هنا!
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, get_rls_context
from app.db.models import Idea, IdeaStage
from app.db.session import RLSContext, get_db_session
from app.demo.limits import consume_run_quota, enforce_idea_length, verify_turnstile
from app.guardrail.client import screen_text
from app.schemas.idea import IdeaCreate, IdeaListResponse, IdeaResponse

router = APIRouter(prefix="/ideas", tags=["ideas"])


# ── Dependency: DB session مع RLS context للـ current user ──

async def get_rls_db(
    current_user: CurrentUser,
) -> RLSContext:
    return get_rls_context(current_user)


# ── POST /ideas ──────────────────────────────────────────────

@router.post(
    "",
    response_model=IdeaResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a new idea",
)
async def create_idea(
    body: IdeaCreate,
    current_user: CurrentUser,
    request: Request,
) -> IdeaResponse:
    """
    أي مستخدم يمكنه تقديم فكرة.
    الـ owner_id يُضبط تلقائياً من الـ JWT — المستخدم لا يختاره.
    Guests: Turnstile + Redis caps + guardrail on input.
    """
    enforce_idea_length(body.title, body.description)

    is_guest = bool(getattr(current_user, "is_guest", False))
    if is_guest:
        await verify_turnstile(request, body.turnstile_token)

    rls_ctx = get_rls_context(current_user)

    async with get_db_session(rls_ctx) as db:
        await screen_text(
            f"{body.title}\n\n{body.description}",
            checkpoint="user_input",
            idea_id=None,
            db=db,
        )

        # Charge daily LLM-run quota only after the input passes the guardrail
        # so visitors testing "Try an injection" (0 LLM calls) keep their 2 runs/day.
        if is_guest:
            await consume_run_quota(request, current_user.id)

        idea = Idea(
            owner_id=current_user.id,
            title=body.title,
            description=body.description,
            current_stage=IdeaStage.INTAKE.value,
            is_example=False,
        )
        db.add(idea)
        await db.flush()   # يحصل على الـ id قبل commit
        # RAG: store embedding (Ollama nomic-embed-text, mock fallback)
        from app.rag.retrieval import embed_and_store_idea

        await embed_and_store_idea(
            db,
            idea,
            actor_id=current_user.id,
            actor_role=current_user.role,
        )
        await db.refresh(idea)
        return IdeaResponse.model_validate(idea)


# ── GET /ideas ───────────────────────────────────────────────

@router.get(
    "",
    response_model=IdeaListResponse,
    summary="List ideas (RLS-filtered)",
)
async def list_ideas(
    current_user: CurrentUser,
    skip: int = 0,
    limit: int = 20,
) -> IdeaListResponse:
    """
    الـ RLS في PostgreSQL تفلتر الأفكار تلقائياً:
    - owner: يرى أفكاره فقط
    - reviewer/admin: يرى كل الأفكار
    """
    rls_ctx = get_rls_context(current_user)

    async with get_db_session(rls_ctx) as db:
        # count
        count_q = select(func.count()).select_from(Idea)
        total = (await db.execute(count_q)).scalar_one()

        # items
        items_q = (
            select(Idea)
            .order_by(Idea.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        rows = (await db.execute(items_q)).scalars().all()

        return IdeaListResponse(
            items=[IdeaResponse.model_validate(r) for r in rows],
            total=total,
        )


# ── GET /ideas/{id} ──────────────────────────────────────────

@router.get(
    "/{idea_id}",
    response_model=IdeaResponse,
    summary="Get idea by ID",
)
async def get_idea(
    idea_id: uuid.UUID,
    current_user: CurrentUser,
) -> IdeaResponse:
    """
    إذا كان المستخدم لا يملك صلاحية رؤية هذه الفكرة،
    الـ RLS ستُعيد None — نُرجع 404 (ليس 403) لمنع enumeration attacks.
    """
    rls_ctx = get_rls_context(current_user)

    async with get_db_session(rls_ctx) as db:
        q = select(Idea).where(Idea.id == idea_id)
        idea = (await db.execute(q)).scalar_one_or_none()

        if idea is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Idea not found",
            )

        return IdeaResponse.model_validate(idea)
