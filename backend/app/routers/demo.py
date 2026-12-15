"""
Public demo endpoints
=====================
Guest session, demo status, under-the-hood, audit verify, evidence, FP report.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from app.core.config import get_settings
from app.core.deps import CurrentUser, get_rls_context
from app.db.models import (
    EvidenceClaim,
    GuardrailEvent,
    Idea,
    LlmCall,
    StageRun,
)
from app.db.session import MigrationsSessionLocal, get_db_session
from app.demo.guest import create_guest_user
from app.demo.limits import (
    check_global_cap,
    consume_false_positive_quota,
    consume_guest_session_quota,
    demo_runs_allowed,
)
from app.rag.embeddings import real_embeddings_configured
from app.guardrail.client import probe_guardrail_health

router = APIRouter(tags=["demo"])


class GuestSessionResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: uuid.UUID
    expires_at: datetime | None
    is_guest: bool = True


class DemoStatusResponse(BaseModel):
    demo_runs_enabled: bool
    runs_available: bool
    examples_only: bool
    message: str
    turnstile_site_key: str
    max_idea_chars: int
    guest_runs_per_day: int
    video_url: str
    portfolio_url: str
    github_url: str
    case_study_url: str
    guardrail_repo_url: str
    research_pdf_url: str
    # ready | warming_up | disabled | misconfigured
    guardrail_status: str
    guardrail_message: str
    guardrail_tau: float
    guardrail_variant: str
    similar_search_enabled: bool


class LlmTimelineItem(BaseModel):
    id: uuid.UUID
    stage: str | None
    stage_run_id: uuid.UUID | None
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    status: str
    finish_reason: str | None
    error_message: str | None
    called_at: datetime
    is_fallback: bool = False


class GuardrailTimelineItem(BaseModel):
    id: uuid.UUID
    checkpoint: str
    decision: str
    categories: list[Any]
    score: float | None
    tau: float
    variant: str
    latency_ms: int
    false_positive: bool
    created_at: datetime


class UnderTheHoodResponse(BaseModel):
    idea_id: uuid.UUID
    llm_calls: list[LlmTimelineItem]
    guardrail_events: list[GuardrailTimelineItem]


class AuditVerifyResponse(BaseModel):
    ok: bool
    broken_at: int | None = None
    detail: str


class EvidenceItem(BaseModel):
    id: uuid.UUID
    stage: str
    claim: str
    source_url: str | None
    retrieved_at: datetime
    confidence: float
    kind: str  # sourced | estimate


class EvidenceResponse(BaseModel):
    idea_id: uuid.UUID
    sourced_facts: list[EvidenceItem]
    model_estimates: list[EvidenceItem]


class FalsePositiveRequest(BaseModel):
    event_id: uuid.UUID


@router.post(
    "/demo/guest-session",
    response_model=GuestSessionResponse,
    summary="Create anonymous guest JWT (no signup)",
)
async def guest_session(request: Request) -> GuestSessionResponse:
    # Always allow guest identity so examples remain browsable when runs are paused,
    # but cap how many sessions one IP can open per hour.
    await consume_guest_session_quota(request)
    user, token = await create_guest_user()
    return GuestSessionResponse(
        access_token=token,
        user_id=user.id,
        expires_at=user.expires_at,
        is_guest=True,
    )


@router.get("/demo/status", response_model=DemoStatusResponse)
async def demo_status(request: Request) -> DemoStatusResponse:
    settings = get_settings()
    enabled = demo_runs_allowed()
    global_ok = await check_global_cap(request) if enabled else False
    examples_only = (not enabled) or (not global_ok)
    if not enabled:
        msg = "Live runs are paused. Explore the pre-computed example ideas."
    elif not global_ok:
        msg = (
            "Daily demo capacity reached. "
            "Browse example runs — full pipeline, zero LLM calls."
        )
    else:
        msg = (
            f"You can run up to {settings.demo_guest_runs_per_day} "
            "idea(s) per day. Do not enter personal or confidential data."
        )

    g_status = await probe_guardrail_health()
    if g_status == "warming_up":
        g_msg = (
            "Guardrail warming up (free Hugging Face Space may be asleep). "
            "Try again in a minute — runs fail closed until it is ready."
        )
    elif g_status == "ready":
        g_msg = "Guardrail ready (binary prompt-injection screen)."
    elif g_status == "disabled":
        g_msg = "Guardrail disabled."
    else:
        g_msg = "Guardrail URL/key not configured."

    return DemoStatusResponse(
        demo_runs_enabled=enabled,
        runs_available=enabled and global_ok,
        examples_only=examples_only,
        message=msg,
        turnstile_site_key=settings.demo_turnstile_site_key,
        max_idea_chars=settings.demo_max_idea_chars,
        guest_runs_per_day=settings.demo_guest_runs_per_day,
        video_url=settings.demo_video_url,
        portfolio_url=settings.demo_portfolio_url,
        github_url=settings.demo_github_url,
        case_study_url=settings.demo_case_study_url,
        guardrail_repo_url=settings.demo_guardrail_repo_url,
        research_pdf_url=settings.demo_research_pdf_url,
        guardrail_status=g_status,
        guardrail_message=g_msg,
        guardrail_tau=settings.guardrail_tau_fpr5,
        guardrail_variant=settings.guardrail_model_variant,
        similar_search_enabled=real_embeddings_configured(),
    )


@router.get(
    "/ideas/{idea_id}/under-the-hood",
    response_model=UnderTheHoodResponse,
)
async def under_the_hood(
    idea_id: uuid.UUID,
    current_user: CurrentUser,
) -> UnderTheHoodResponse:
    rls_ctx = get_rls_context(current_user)
    async with get_db_session(rls_ctx) as db:
        idea = (
            await db.execute(select(Idea).where(Idea.id == idea_id))
        ).scalar_one_or_none()
        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        runs = (
            await db.execute(
                select(StageRun).where(StageRun.idea_id == idea_id)
            )
        ).scalars().all()
        run_by_id = {r.id: r for r in runs}
        run_ids = list(run_by_id.keys())

        llm_rows: list[LlmCall] = []
        if run_ids:
            llm_rows = (
                await db.execute(
                    select(LlmCall)
                    .where(LlmCall.stage_run_id.in_(run_ids))
                    .order_by(LlmCall.called_at.asc())
                )
            ).scalars().all()

        gr_rows = (
            await db.execute(
                select(GuardrailEvent)
                .where(GuardrailEvent.idea_id == idea_id)
                .order_by(GuardrailEvent.created_at.asc())
            )
        ).scalars().all()

        timeline: list[LlmTimelineItem] = []
        for c in llm_rows:
            sr = run_by_id.get(c.stage_run_id) if c.stage_run_id else None
            timeline.append(
                LlmTimelineItem(
                    id=c.id,
                    stage=sr.stage if sr else None,
                    stage_run_id=c.stage_run_id,
                    provider=c.provider,
                    model=c.model,
                    tokens_in=int(c.tokens_in or 0),
                    tokens_out=int(c.tokens_out or 0),
                    latency_ms=int(c.latency_ms or 0),
                    status=c.status,
                    finish_reason=c.finish_reason,
                    error_message=c.error_message,
                    called_at=c.called_at or datetime.now(timezone.utc),
                    is_fallback=(c.status == "fallback_used" or "fallback" in (c.status or "")),
                )
            )

        settings = get_settings()
        return UnderTheHoodResponse(
            idea_id=idea_id,
            llm_calls=timeline,
            guardrail_events=[
                GuardrailTimelineItem(
                    id=g.id,
                    checkpoint=g.checkpoint,
                    decision=g.decision,
                    categories=list(g.categories or []),
                    score=float(g.score) if g.score is not None else None,
                    tau=settings.guardrail_tau_fpr5,
                    variant=settings.guardrail_model_variant,
                    latency_ms=int(g.latency_ms or 0),
                    false_positive=bool(g.false_positive),
                    created_at=g.created_at or datetime.now(timezone.utc),
                )
                for g in gr_rows
            ],
        )


@router.post(
    "/ideas/{idea_id}/audit/verify",
    response_model=AuditVerifyResponse,
)
async def verify_audit(
    idea_id: uuid.UUID,
    current_user: CurrentUser,
) -> AuditVerifyResponse:
    """Re-check Postgres hash chain (server-side)."""
    rls_ctx = get_rls_context(current_user)
    async with get_db_session(rls_ctx) as db:
        idea = (
            await db.execute(select(Idea).where(Idea.id == idea_id))
        ).scalar_one_or_none()
        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

    # Migrator session: RLS would hide other ideas' rows and look like a broken chain.
    # RETURNS TABLE(record_id UUID, seq BIGINT, is_valid BOOLEAN)
    async with MigrationsSessionLocal() as session:
        rows = (
            await session.execute(
                text("SELECT record_id, seq, is_valid FROM verify_audit_chain()")
            )
        ).all()

    broken_at: int | None = None
    for _record_id, seq, is_valid in rows:
        if not is_valid:
            broken_at = int(seq)
            break

    if broken_at is not None:
        return AuditVerifyResponse(
            ok=False,
            broken_at=broken_at,
            detail=f"Hash chain broken at sequence {broken_at}",
        )
    return AuditVerifyResponse(
        ok=True,
        detail=f"Hash chain intact ({len(rows)} record(s) checked)",
    )

@router.get(
    "/ideas/{idea_id}/evidence",
    response_model=EvidenceResponse,
)
async def get_evidence(
    idea_id: uuid.UUID,
    current_user: CurrentUser,
) -> EvidenceResponse:
    rls_ctx = get_rls_context(current_user)
    async with get_db_session(rls_ctx) as db:
        idea = (
            await db.execute(select(Idea).where(Idea.id == idea_id))
        ).scalar_one_or_none()
        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        rows = (
            await db.execute(
                select(EvidenceClaim)
                .where(EvidenceClaim.idea_id == idea_id)
                .order_by(EvidenceClaim.created_at.asc())
            )
        ).scalars().all()

    sourced: list[EvidenceItem] = []
    estimates: list[EvidenceItem] = []
    for r in rows:
        item = EvidenceItem(
            id=r.id,
            stage=r.stage,
            claim=r.claim,
            source_url=r.source_url,
            retrieved_at=r.retrieved_at,
            confidence=float(r.confidence or 0),
            kind="sourced" if r.source_url else "estimate",
        )
        if r.source_url:
            sourced.append(item)
        else:
            estimates.append(item)
    return EvidenceResponse(
        idea_id=idea_id,
        sourced_facts=sourced,
        model_estimates=estimates,
    )


@router.post(
    "/ideas/{idea_id}/guardrail/false-positive",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
async def report_false_positive(
    idea_id: uuid.UUID,
    body: FalsePositiveRequest,
    current_user: CurrentUser,
    request: Request,
) -> None:
    """Mark a blocked event. The body is only an event id — no text is stored."""
    await consume_false_positive_quota(request, current_user.id)
    rls_ctx = get_rls_context(current_user)
    async with get_db_session(rls_ctx) as db:
        idea = (
            await db.execute(select(Idea).where(Idea.id == idea_id))
        ).scalar_one_or_none()
        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")
        if idea.owner_id != current_user.id and current_user.role != "admin":
            raise HTTPException(status_code=403, detail="Only the idea owner can report FP")
        ev = (
            await db.execute(
                select(GuardrailEvent).where(
                    GuardrailEvent.id == body.event_id,
                    GuardrailEvent.idea_id == idea_id,
                )
            )
        ).scalar_one_or_none()
        if ev is None:
            raise HTTPException(status_code=404, detail="Guardrail event not found")
        if ev.decision == "allow":
            raise HTTPException(
                status_code=400,
                detail="Only blocked screens can be reported as false positives",
            )
        ev.false_positive = True
