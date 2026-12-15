"""
Runs Router — Agent Execution Endpoints
=========================================

يربط بين FastAPI و LangGraph:

POST /ideas/{idea_id}/evaluate
    → يُشغِّل الـ Evaluator agent (async)
    → graph يتوقف عند interrupt()
    → يُعيد نتيجة التقييم + status: "awaiting_approval"

POST /ideas/{idea_id}/decide  (reviewer/admin فقط)
    → يُرسل قرار الـ reviewer للـ graph
    → graph يستأنف من interrupt()
    → يُعيد النتيجة النهائية + يحدّث DB
"""

import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.clarifications import (
    AUDIT_EVENT_OWNER_ANSWERS,
    MAX_CLARIFICATION_ROUNDS,
    can_owner_answer,
    format_owner_answers,
    merge_owner_answers,
)
from app.agents.idea_context import extract_owner_price_eur
from app.demo.audit_meta import sanitize_audit_meta
from app.agents.override import (
    agent_recommendation_from_output,
    is_approve_override,
)
from app.agents.send_back import (
    SEND_BACK_TARGETS,
    compose_send_back_feedback,
    is_valid_send_back_target,
    stages_after,
)
from app.core.deps import (
    CurrentUser,
    ReviewerOrAdminUser,
    assert_not_idea_owner,
    get_rls_context,
    get_user_from_token_string,
)
from app.db.models import (
    Approval, ApprovalDecision, Idea, IdeaStage, IntakeOwnerAnswer, LlmCall, StageRun,
    StageRunStatus, User,
)
from app.db.pipeline_ops import advance_stage, bind_thread
from app.db.session import AsyncSessionLocal, MigrationsSessionLocal, get_db_session
from app.guardrail.client import screen_text
from app.llm.wrapper import LLMAllProvidersFailed, brief_provider_reason

router = APIRouter(prefix="/ideas", tags=["runs"])


async def _screen_reviewer_comment(
    comment: str,
    *,
    idea_id: uuid.UUID,
    stage_run_id: uuid.UUID | None = None,
    db: AsyncSession,
) -> None:
    """Checkpoint: reviewer_comment (paper deployment case study)."""
    text = (comment or "").strip()
    if not text:
        return
    await screen_text(
        text,
        checkpoint="reviewer_comment",
        idea_id=idea_id,
        stage_run_id=stage_run_id,
        db=db,
    )


# ── Schemas ───────────────────────────────────────────────────

class DecideRequest(BaseModel):
    decision: ApprovalDecision  # approved | rejected | edited | send_back
    comment:  str = ""
    # Required when decision=send_back (Critic → earlier stage)
    send_back_to: str | None = None


class OwnerClarificationRequest(BaseModel):
    """أجوبة الـ owner على clarifying_questions (نفس الترتيب)."""
    answers: list[str] = Field(..., min_length=1)


class OwnerClarificationResponse(BaseModel):
    stage_run_id:         uuid.UUID
    clarification_round:  int
    max_rounds:           int = MAX_CLARIFICATION_ROUNDS
    should_rerun:         bool = True
    message:              str


class RunResponse(BaseModel):
    stage_run_id:    uuid.UUID
    thread_id:       str
    status:          str              # "awaiting_approval" | "approved" | "rejected" | "sent_back"
    intake_result:   dict | None = None
    evaluation:      dict | None = None
    market_analysis: dict | None = None
    business_case:   dict | None = None
    critique:        dict | None = None
    message:         str = ""
    send_back_to:    str | None = None
    send_back_feedback: str | None = None


class StageCostBreakdown(BaseModel):
    stage:             str
    calls:             int
    tokens_in:         int
    tokens_out:        int
    cost_eur:          float
    latency_ms_total:  int
    providers:         list[str]


class LlmCallRow(BaseModel):
    id:            uuid.UUID
    stage:         str
    provider:      str
    model:         str
    status:        str
    latency_ms:    int
    tokens_in:     int
    tokens_out:    int
    cost_eur:      float
    error_message: str | None = None
    finish_reason: str | None = None
    is_mock:       bool = False
    called_at:     datetime | None = None


class IdeaCostResponse(BaseModel):
    """تجميع llm_calls لفكرة واحدة — Priority #4 Operations."""
    idea_id:           uuid.UUID
    total_calls:       int
    total_tokens_in:   int
    total_tokens_out:  int
    total_cost_eur:    float
    total_latency_ms:  int
    by_stage:          list[StageCostBreakdown]
    calls:             list[LlmCallRow] = []
    # تكلفة من جدول أسعار تقديري — ليست فاتورة مزوّد
    cost_is_estimated: bool = True


class StageSnapshot(BaseModel):
    stage:         str
    status:        str
    run_number:    int
    stage_run_id:  uuid.UUID
    output:        dict | None = None
    error_message: str | None = None


class PipelineResponse(BaseModel):
    """
    لقطة الـ pipeline بعد refresh.
    آخر StageRun لكل مرحلة + مخرجات مسطّحة للـ UI.
    """
    idea_id:         uuid.UUID
    current_stage:   str
    stages:          list[StageSnapshot]
    intake_result:   dict | None = None
    evaluation:      dict | None = None
    market_analysis: dict | None = None
    business_case:   dict | None = None
    critique:        dict | None = None
    # مراحل downstream بعد send-back — تُعاد عند وصول الـ pipeline لها
    stale_stages:    list[str] = []
    # إن وُجد StageRun بحالة running وفيه output → ينتظر موافقة
    awaiting_stage:  str | None = None
    # آخر فشل للمرحلة الحالية — للـ Retry في الـ UI
    failed_stage:    str | None = None
    failed_error:    str | None = None
    # Owner clarification loop (Intake)
    clarification_round: int = 0
    still_incomplete:    bool = False


class ApprovalHistoryItem(BaseModel):
    """سجل قرار بشري واحد — Priority #1 Human approval transparency."""
    id:              uuid.UUID
    stage:           str
    run_number:      int
    decision:        str
    comment:         str | None = None
    edit_payload:    dict | None = None
    decided_by_email: str | None = None
    decided_by_name:  str | None = None
    decided_at:      datetime


class ApprovalHistoryResponse(BaseModel):
    idea_id:    uuid.UUID
    approvals:  list[ApprovalHistoryItem]


# ── POST /ideas/{idea_id}/evaluate ───────────────────────────

@router.post(
    "/{idea_id}/evaluate",
    response_model=RunResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start the Evaluator Agent for an idea",
)
async def start_evaluation(
    idea_id: uuid.UUID,
    current_user: CurrentUser,
    request: Request,            # للوصول إلى app.state.evaluator_graph
) -> RunResponse:
    """
    HTTP 202 Accepted: المعالجة بدأت لكن لم تنتهِ — ننتظر موافقة بشرية.

    الـ graph يعمل async:
    1. evaluate_idea_node → تقييم LLM
    2. human_approval_node → interrupt() → يتوقف هنا
    3. ainvoke() يُعيد الـ state عند نقطة التوقف
    """
    rls_ctx = get_rls_context(current_user)
    graph = request.app.state.evaluator_graph

    async with get_db_session(rls_ctx) as db:
        # 1. تحقق من وجود الفكرة (RLS تتحقق من الصلاحية)
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        if idea.current_stage != IdeaStage.EVALUATION.value:
            raise HTTPException(
                status_code=400,
                detail=f"Idea is in stage '{idea.current_stage}', expected 'evaluation' (complete intake first)",
            )

        # 2. أنشئ StageRun record
        stage_run = StageRun(
            idea_id=idea_id,
            stage=IdeaStage.EVALUATION.value,
            run_number=1,
            status=StageRunStatus.RUNNING.value,
        )
        db.add(stage_run)
        await db.flush()
        stage_run_id = stage_run.id

        # 3. ربط الـ idea بـ LangGraph thread_id
        thread_id = str(stage_run_id)
        await bind_thread(
            db,
            idea_id=idea_id,
            thread_id=thread_id,
            actor_id=current_user.id,
            actor_role=current_user.role,
        )

        # نحفظ البيانات قبل الخروج من الـ session
        idea_title = idea.title
        idea_description = idea.description

    # 4. شغّل الـ graph بشكل async (خارج DB session لتجنب deadlocks)
    config = {"configurable": {"thread_id": thread_id}}

    initial_state = {
        "idea_id":            str(idea_id),
        "owner_id":           str(current_user.id),
        "viewer_id":          str(current_user.id),
        "viewer_role":        current_user.role,
        "stage_run_id":       str(stage_run_id),
        "title":              idea_title,
        "description":        idea_description,
        "reviewer_feedback":  None,
        "evaluation":         None,
        "llm_call_log":       None,
        "human_decision":     None,
        "human_comment":      None,
        "error":              None,
        "langfuse_trace_id":  None,  # يُملأ تلقائياً داخل evaluate_idea_node
    }

    # ainvoke → يتوقف عند interrupt() ويُعيد الـ state
    result = await graph.ainvoke(initial_state, config=config)

    # 5. احفظ LLM call log في DB (إذا وُجد)
    if result.get("llm_call_log"):
        await _save_llm_call_log(result["llm_call_log"])

    # 6. تحقق هل الـ graph في حالة انتظار موافقة؟
    state_snapshot = await graph.aget_state(config)
    is_interrupted  = len(state_snapshot.next) > 0

    return RunResponse(
        stage_run_id=stage_run_id,
        thread_id=thread_id,
        status="awaiting_approval" if is_interrupted else "completed",
        evaluation=result.get("evaluation"),
        message=(
            "Evaluation complete. Awaiting reviewer approval."
            if is_interrupted
            else "Evaluation pipeline completed."
        ),
    )


# ── Helper: Save LLM Call Log ─────────────────────────────────

async def _save_llm_call_log(log: dict) -> None:
    """
    يحفظ بيانات استدعاء الـ LLM في llm_calls table.

    لماذا AsyncSessionLocal مباشرة وليس get_anonymous_db؟
        get_anonymous_db هو async generator لـ FastAPI Depends.
        استخدامه مع async for/break لا يضمن تنفيذ commit().
        AsyncSessionLocal مباشرة أوضح وأكثر أماناً هنا.

    لماذا بدون RLS؟
        llm_calls بيانات operations (monitoring، cost tracking).
        ليست بيانات مستخدم — لا نحتاج Row Level Security.
    """
    async with AsyncSessionLocal() as session:
        try:
            llm_call = LlmCall(
                stage_run_id=uuid.UUID(log["stage_run_id"]) if log.get("stage_run_id") else None,
                provider=log["provider"],
                model=log["model"],
                tokens_in=log.get("tokens_in", 0),
                tokens_out=log.get("tokens_out", 0),
                cost_eur=log.get("cost_eur", 0.0),
                latency_ms=log["latency_ms"],
                status=log["status"],
                error_message=log.get("error_message"),
                finish_reason=log.get("finish_reason"),
            )
            session.add(llm_call)
            await session.commit()
        except Exception as e:
            await session.rollback()
            print(f"⚠️  Failed to save llm_call_log: {e}")


def _ui_error(exc: BaseException) -> str:
    """Stage failure text for SSE + stage_runs.error_message (shown in the UI): no raw exception text."""
    if isinstance(exc, LLMAllProvidersFailed):
        return exc.user_message()
    return f"Stage failed: {type(exc).__name__} (details in server logs)"


async def _save_provider_failure_logs(
    stage_run_id: uuid.UUID | None,
    exc: BaseException,
) -> None:
    """Persist per-provider failure rows when the whole chain dies (no silent mock)."""
    if not isinstance(exc, LLMAllProvidersFailed):
        return
    for log in exc.attempt_logs:
        await _save_llm_call_log(
            {
                "stage_run_id": str(stage_run_id) if stage_run_id else None,
                "provider": log.provider,
                "model": log.model,
                "tokens_in": log.tokens_in,
                "tokens_out": log.tokens_out,
                "cost_eur": log.cost_eur,
                "latency_ms": log.latency_ms,
                "status": log.status,
                "error_message": log.error_message,
                "finish_reason": log.finish_reason,
            }
        )


async def _persist_agent_output(stage_run_id: uuid.UUID, agent_out: dict) -> None:
    """
    يحفظ مخرجات الـ agent فور انتهاء الـ LLM (قبل/أثناء انتظار الموافقة).

    لماذا؟
        بدون هذا، refresh الصفحة أثناء awaiting_approval يضيّع النتيجة
        لأننا كنّا نحفظ فقط عند decide.
    """
    if not agent_out:
        return
    # migrator BYPASSRLS — system write after agent; not a user JWT path
    async with MigrationsSessionLocal() as session:
        try:
            sr = await session.get(StageRun, stage_run_id)
            if sr is None:
                return
            existing = dict(sr.agent_output or {})
            existing.update(agent_out)
            sr.agent_output = existing
            market = agent_out.get("market_analysis")
            if isinstance(market, dict):
                from app.agents.evidence import persist_market_evidence

                await persist_market_evidence(
                    session, idea_id=sr.idea_id, market_analysis=market
                )
            await session.commit()
        except Exception as e:
            await session.rollback()
            print(f"⚠️  Failed to persist agent_output: {e}")


async def _mark_stage_run_failed(stage_run_id: uuid.UUID, error: str) -> None:
    """
    يُغلق StageRun عند فشل الـ stream/LLM بدل تركه running للأبد.

    لماذا؟
        Priority #4 Operations: فكرة معلّقة على running بدون error_message
        تمنع التشخيص وإعادة المحاولة بوضوح.
        System write عبر migrator (BYPASSRLS) — ليس مسار JWT.
    """
    async with MigrationsSessionLocal() as session:
        try:
            sr = await session.get(StageRun, stage_run_id)
            if sr is None:
                return
            if sr.status in (
                StageRunStatus.APPROVED.value,
                StageRunStatus.REJECTED.value,
                StageRunStatus.EDITED.value,
            ):
                return
            sr.status = StageRunStatus.FAILED.value
            sr.error_message = (error or "unknown error")[:2000]
            sr.completed_at = datetime.now(timezone.utc)
            await session.commit()
        except Exception as e:
            await session.rollback()
            print(f"⚠️  Failed to mark stage_run failed: {e}")


async def _claim_stage_run_for_decision(
    db: AsyncSession,
    *,
    idea_id: uuid.UUID,
    stage: str,
    stage_run_id: uuid.UUID | None = None,
) -> StageRun:
    """
    Concurrent approvals: يقفل صف StageRun (FOR UPDATE) ويحوّله إلى deciding.
    المراجع الثاني يحصل على 409 — المرحلة التالية تُفتح مرة واحدة فقط.
    """
    q = select(StageRun).where(
        StageRun.idea_id == idea_id,
        StageRun.stage == stage,
    )
    if stage_run_id is not None:
        q = q.where(StageRun.id == stage_run_id)
    else:
        q = q.where(StageRun.status == StageRunStatus.RUNNING.value)

    q = q.order_by(StageRun.started_at.desc()).with_for_update()
    stage_run = (await db.execute(q)).scalars().first()

    if stage_run is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No running stage awaiting approval (already decided by another reviewer?)",
        )
    if stage_run.status != StageRunStatus.RUNNING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Stage run is '{stage_run.status}', not awaiting a decision",
        )

    existing = (await db.execute(
        select(Approval.id).where(Approval.stage_run_id == stage_run.id)
    )).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This stage run already has a decision",
        )

    stage_run.status = StageRunStatus.DECIDING.value
    await db.flush()
    return stage_run


async def _add_approval_exclusive(
    db: AsyncSession,
    *,
    stage_run_id: uuid.UUID,
    idea_id: uuid.UUID,
    decided_by: uuid.UUID,
    decision: str,
    comment: str | None,
    edit_payload: dict | None,
) -> None:
    """Insert Approval; UNIQUE(stage_run_id) → 409 on concurrent double-insert."""
    db.add(Approval(
        stage_run_id=stage_run_id,
        idea_id=idea_id,
        decided_by=decided_by,
        decision=decision,
        comment=comment,
        edit_payload=edit_payload,
    ))
    try:
        await db.flush()
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent decision: another reviewer already decided this stage run",
        ) from exc


def _thread_id_as_uuid(thread_id: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(thread_id)
    except (ValueError, TypeError):
        return None


async def _load_owner_answers(db: AsyncSession, idea_id: uuid.UUID) -> tuple[str | None, int]:
    """(merged owner answers, clarification round) from the append-only intake_owner_answers table."""
    rows = (await db.execute(
        select(IntakeOwnerAnswer.round, IntakeOwnerAnswer.answers)
        .where(IntakeOwnerAnswer.idea_id == idea_id)
        .order_by(IntakeOwnerAnswer.round)
    )).all()
    merged: str | None = None
    for row in rows:
        merged = merge_owner_answers(merged, row.answers)
    return (merged or None), (int(rows[-1].round) if rows else 0)


async def _load_owner_context(db: AsyncSession, idea_id: uuid.UUID) -> tuple[str | None, float | None]:
    """Returns (owner_answers, owner_stated_price_eur) for every agent."""
    answers, _ = await _load_owner_answers(db, idea_id)
    return answers, extract_owner_price_eur(answers)


async def _pending_send_back_feedback(
    db: AsyncSession, idea_id: uuid.UUID, stage: str
) -> str | None:
    """Critic send-back feedback for `stage`, stored on the approval, until a
    non-failed run of that stage has started after it (a failed retry keeps it)."""
    row = (await db.execute(
        select(Approval.edit_payload, Approval.decided_at)
        .where(
            Approval.idea_id == idea_id,
            Approval.decision == ApprovalDecision.SEND_BACK.value,
            Approval.edit_payload["send_back_to"].astext == stage,
        )
        .order_by(Approval.decided_at.desc())
        .limit(1)
    )).first()
    if row is None:
        return None
    consumed = (await db.execute(
        select(func.count()).select_from(StageRun).where(
            StageRun.idea_id == idea_id,
            StageRun.stage == stage,
            StageRun.started_at > row.decided_at,
            StageRun.status != StageRunStatus.FAILED.value,
        )
    )).scalar_one()
    return None if consumed else (row.edit_payload or {}).get("feedback")


_NON_DISPLAY_STATUSES = frozenset(
    {
        StageRunStatus.FAILED.value,
        StageRunStatus.STALE.value,
        StageRunStatus.SENT_BACK.value,
        StageRunStatus.REJECTED.value,
    }
)


async def _mark_downstream_stale(
    db: AsyncSession,
    *,
    idea_id: uuid.UUID,
    target_stage: str,
    exclude_run_id: uuid.UUID | None = None,
) -> list[str]:
    """
    After send-back to target_stage, mark later stages' runs as stale
    so the UI does not treat old Critic/Market/… outputs as current.
    Returns the list of stage names that were marked.
    """
    marked: list[str] = []
    for stage in stages_after(target_stage):
        runs = (
            await db.execute(
                select(StageRun).where(
                    StageRun.idea_id == idea_id,
                    StageRun.stage == stage,
                )
            )
        ).scalars().all()
        stage_touched = False
        for run in runs:
            if exclude_run_id is not None and run.id == exclude_run_id:
                continue
            if run.status in (
                StageRunStatus.STALE.value,
                StageRunStatus.FAILED.value,
                StageRunStatus.REJECTED.value,
            ):
                continue
            run.status = StageRunStatus.STALE.value
            stage_touched = True
        if stage_touched:
            marked.append(stage)
    return marked


def _require_override_comment(
    *,
    stage: str,
    decision: ApprovalDecision,
    comment: str,
    agent_output: dict | None,
) -> dict | None:
    """
    If Approve overrides a negative agent reco → comment required.
    Returns edit_payload fragment for the approval row, or None.
    """
    if decision != ApprovalDecision.APPROVED:
        return None
    reco = agent_recommendation_from_output(stage, agent_output)
    if not is_approve_override(stage, reco):
        return None
    if not (comment or "").strip():
        raise HTTPException(
            status_code=400,
            detail=(
                f"Override reason required: agent recommended '{reco}' "
                "but you are approving. Add a comment explaining why."
            ),
        )
    return {
        "override": True,
        "agent_recommendation": reco,
        "reason": comment.strip(),
    }


# ── POST /ideas/{idea_id}/intake-decide ───────────────────────

@router.post(
    "/{idea_id}/intake-decide",
    response_model=RunResponse,
    summary="Submit intake decision (reviewer/admin only)",
)
async def decide_on_intake(
    idea_id: uuid.UUID,
    body: DecideRequest,
    current_user: ReviewerOrAdminUser,
    request: Request,
) -> RunResponse:
    """موافقة Intake → evaluation. Edit → يبقى intake مع feedback."""
    rls_ctx = get_rls_context(current_user)
    graph = request.app.state.intake_graph

    if body.decision == ApprovalDecision.EDITED and not (body.comment or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Edit requires clarifying answers in the comment",
        )

    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        assert_not_idea_owner(idea, current_user)
        await _screen_reviewer_comment(
            body.comment, idea_id=idea_id, db=db
        )

        if idea.current_stage != IdeaStage.INTAKE.value:
            raise HTTPException(
                status_code=400,
                detail=f"Idea is in '{idea.current_stage}', expected 'intake'",
            )

        if not idea.langgraph_thread_id:
            raise HTTPException(status_code=400, detail="No active intake run found")

        thread_id = idea.langgraph_thread_id
        config = {"configurable": {"thread_id": thread_id}}
        state_snapshot = await graph.aget_state(config)
        if not state_snapshot.next:
            raise HTTPException(status_code=400, detail="Intake is not awaiting approval")

        stage_run = await _claim_stage_run_for_decision(
            db,
            idea_id=idea_id,
            stage=IdeaStage.INTAKE.value,
            stage_run_id=_thread_id_as_uuid(thread_id),
        )
        stage_run_id = stage_run.id

    try:
        result = await graph.ainvoke(
            Command(resume={"decision": body.decision.value, "comment": body.comment}),
            config=config,
        )
    except Exception:
        await _mark_stage_run_failed(stage_run_id, "graph resume failed after claim")
        raise

    rls_ctx = get_rls_context(current_user)
    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if body.decision == ApprovalDecision.APPROVED:
            to_stage = IdeaStage.EVALUATION.value
            new_status = "approved"
            msg = "Intake approved! Ready for AI evaluation."
        elif body.decision == ApprovalDecision.REJECTED:
            to_stage = IdeaStage.REJECTED.value
            new_status = "rejected"
            msg = "Idea rejected at intake."
        else:
            to_stage = IdeaStage.INTAKE.value
            new_status = "edited"
            msg = "Clarifications noted. Re-run intake with the new answers."
        await advance_stage(
            db,
            idea_id=idea_id,
            from_stage=IdeaStage.INTAKE.value,
            to_stage=to_stage,
            actor_id=current_user.id,
            actor_role=current_user.role,
        )

        stage_run = (await db.execute(
            select(StageRun).where(StageRun.id == stage_run_id)
        )).scalar_one_or_none()
        if stage_run:
            stage_run.status = new_status
            agent_out: dict = {}
            if result.get("intake_result"):
                agent_out["intake_result"] = result["intake_result"]
            if body.decision == ApprovalDecision.EDITED:
                agent_out["reviewer_feedback"] = body.comment.strip()
            if agent_out:
                stage_run.agent_output = agent_out

            await _add_approval_exclusive(
                db,
                stage_run_id=stage_run.id,
                idea_id=idea_id,
                decided_by=current_user.id,
                decision=body.decision.value,
                comment=body.comment or None,
                edit_payload=(
                    {"feedback": body.comment.strip()}
                    if body.decision == ApprovalDecision.EDITED
                    else None
                ),
            )

    return RunResponse(
        stage_run_id=stage_run_id,
        thread_id=thread_id,
        status=new_status,
        intake_result=result.get("intake_result"),
        message=msg,
    )


# ── POST /ideas/{idea_id}/intake-clarifications ────────────────

@router.post(
    "/{idea_id}/intake-clarifications",
    response_model=OwnerClarificationResponse,
    summary="Owner submits answers to intake clarifying questions",
)
async def submit_intake_clarifications(
    idea_id: uuid.UUID,
    body: OwnerClarificationRequest,
    current_user: CurrentUser,
) -> OwnerClarificationResponse:
    """
    الـ owner يجاوب على clarifying_questions (حقل owner_answers منفصل).
    حد أقصى جولتين → بعدها escalate للـ reviewer مع still incomplete.
    audit_logs: IDs + round/count فقط (لا نصوص أجوبة).
    """
    rls_ctx = get_rls_context(current_user)

    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        if idea.owner_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="Only the idea owner can submit clarification answers",
            )

        if idea.current_stage != IdeaStage.INTAKE.value:
            raise HTTPException(
                status_code=400,
                detail=f"Idea is in '{idea.current_stage}', expected 'intake'",
            )

        stage_run = (await db.execute(
            select(StageRun)
            .where(
                StageRun.idea_id == idea_id,
                StageRun.stage == IdeaStage.INTAKE.value,
            )
            .order_by(StageRun.started_at.desc())
            .limit(1)
        )).scalar_one_or_none()

        if stage_run is None or not stage_run.agent_output:
            raise HTTPException(status_code=400, detail="No intake result to clarify")

        agent_out = dict(stage_run.agent_output or {})
        intake_result = agent_out.get("intake_result") or {}
        if not isinstance(intake_result, dict):
            raise HTTPException(status_code=400, detail="Invalid intake result")

        recommendation = intake_result.get("recommendation", "")
        still_incomplete = bool(intake_result.get("still_incomplete"))
        _, current_round = await _load_owner_answers(db, idea_id)

        if not can_owner_answer(recommendation, current_round, still_incomplete):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Clarification rounds exhausted or not needed — "
                    "awaiting reviewer (still incomplete)"
                    if current_round >= MAX_CLARIFICATION_ROUNDS or still_incomplete
                    else "Intake does not require owner clarifications"
                ),
            )

        questions = list(intake_result.get("clarifying_questions") or [])
        new_block = format_owner_answers(questions, body.answers)
        if not new_block.strip():
            raise HTTPException(status_code=400, detail="At least one non-empty answer is required")

        new_round = current_round + 1
        db.add(IntakeOwnerAnswer(
            idea_id=idea_id,
            round=new_round,
            answers=new_block,
            answered_by=current_user.id,
        ))
        # أغلق الـ run القديم حتى لا يبقى awaiting؛ الـ UI يعيد تشغيل الـ stream
        stage_run.status = StageRunStatus.EDITED.value

        await db.execute(
            text(
                """
                INSERT INTO audit_logs
                    (actor_user_id, event_type, idea_id, stage_run_id, meta)
                VALUES
                    (:actor_id, :event_type, :idea_id, :stage_run_id, CAST(:meta AS jsonb))
                """
            ),
            {
                "actor_id": str(current_user.id),
                "event_type": AUDIT_EVENT_OWNER_ANSWERS,
                "idea_id": str(idea_id),
                "stage_run_id": str(stage_run.id),
                "meta": json.dumps(
                    sanitize_audit_meta(
                        {
                            "clarification_round": new_round,
                            "answer_count": len([a for a in body.answers if (a or "").strip()]),
                        }
                    )
                ),
            },
        )

        stage_run_id = stage_run.id

    return OwnerClarificationResponse(
        stage_run_id=stage_run_id,
        clarification_round=new_round,
        should_rerun=True,
        message=(
            f"Answers saved (round {new_round}/{MAX_CLARIFICATION_ROUNDS}). "
            "Re-run intake to continue."
        ),
    )


# ── GET /ideas/{idea_id}/intake-stream (SSE) ───────────────────

@router.get(
    "/{idea_id}/intake-stream",
    summary="Stream intake completeness check via SSE",
)
async def intake_stream(
    idea_id: uuid.UUID,
    request: Request,
    token: str = Query(..., description="JWT token"),
    feedback: str | None = Query(None, description="Reviewer notes for edit→re-run"),
):
    current_user = await get_user_from_token_string(token)
    rls_ctx = get_rls_context(current_user)
    graph   = request.app.state.intake_graph

    def sse(event_type: str, **data) -> str:
        return f"data: {json.dumps({'type': event_type, **data})}\n\n"

    async def generate():
        nonlocal feedback
        stage_run_id: uuid.UUID | None = None
        try:
            yield sse("connected", message="Connected to intake stream")

            async with get_db_session(rls_ctx) as db:
                idea = (await db.execute(
                    select(Idea).where(Idea.id == idea_id)
                )).scalar_one_or_none()

                if idea is None:
                    yield sse("error", message="Idea not found")
                    return

                if idea.current_stage != IdeaStage.INTAKE.value:
                    yield sse("error", message=f"Idea is in '{idea.current_stage}', expected 'intake'")
                    return

                # owner answers + round live in intake_owner_answers (append-only)
                inherited_answers, inherited_round = await _load_owner_answers(db, idea_id)

                prev_count = (await db.execute(
                    select(func.count()).select_from(StageRun).where(
                        StageRun.idea_id == idea_id,
                        StageRun.stage == IdeaStage.INTAKE.value,
                    )
                )).scalar_one()

                # send-back feedback lives on the approval; don't rely on the browser passing it
                if not (feedback and feedback.strip()):
                    feedback = await _pending_send_back_feedback(db, idea_id, IdeaStage.INTAKE.value)

                stage_run = StageRun(
                    idea_id=idea_id,
                    stage=IdeaStage.INTAKE.value,
                    run_number=int(prev_count) + 1,
                    status=StageRunStatus.RUNNING.value,
                )
                db.add(stage_run)
                await db.flush()
                stage_run_id = stage_run.id
                await bind_thread(
                    db,
                    idea_id=idea_id,
                    thread_id=str(stage_run_id),
                    actor_id=current_user.id,
                    actor_role=current_user.role,
                )
                idea_title = idea.title
                idea_desc  = idea.description

            has_owner_answers = bool(inherited_answers and str(inherited_answers).strip())
            yield sse(
                "started",
                message=(
                    "Re-checking intake with owner answers"
                    if has_owner_answers
                    else (
                        "Re-checking intake with reviewer notes"
                        if feedback and feedback.strip()
                        else "Intake check started"
                    )
                ),
                stage_run_id=str(stage_run_id),
            )
            yield sse("llm_started", message="Checking idea completeness... 📥")

            config = {"configurable": {"thread_id": str(stage_run_id)}}
            initial_state = {
                "idea_id":              str(idea_id),
                "owner_id":             str(current_user.id),
                "stage_run_id":         str(stage_run_id),
                "title":                idea_title,
                "description":          idea_desc,
                "reviewer_feedback":    (feedback.strip() if feedback else None),
                "owner_answers":        (str(inherited_answers).strip() if has_owner_answers else None),
                "owner_stated_price_eur": (
                    extract_owner_price_eur(str(inherited_answers))
                    if has_owner_answers
                    else None
                ),
                "clarification_round":  inherited_round,
                "intake_result":        None,
                "llm_call_log":         None,
                "human_decision":       None,
                "human_comment":        None,
                "error":                None,
                "langfuse_trace_id":    None,
            }

            result = await graph.ainvoke(initial_state, config=config)

            if result.get("llm_call_log"):
                await _save_llm_call_log(result["llm_call_log"])
                log = result["llm_call_log"]
                yield sse(
                    "llm_complete",
                    provider=log["provider"],
                    model=log["model"],
                    latency_ms=log["latency_ms"],
                    tokens_in=log.get("tokens_in", 0),
                    tokens_out=log.get("tokens_out", 0),
                    cost_eur=log.get("cost_eur", 0),
                )

            intake_out = result.get("intake_result")
            if intake_out:
                persist: dict = {"intake_result": intake_out}
                await _persist_agent_output(stage_run_id, persist)

            state_snapshot = await graph.aget_state(config)
            if len(state_snapshot.next) > 0:
                still = bool((intake_out or {}).get("still_incomplete"))
                msg = (
                    "Still incomplete after 2 clarification rounds — awaiting reviewer. ✅"
                    if still
                    else "Intake check complete! Awaiting reviewer decision. ✅"
                )
                yield sse(
                    "awaiting_approval",
                    message=msg,
                    intake_result=intake_out,
                    thread_id=str(stage_run_id),
                    stage_run_id=str(stage_run_id),
                    clarification_round=inherited_round,
                )
            else:
                yield sse(
                    "complete",
                    intake_result=intake_out,
                    clarification_round=inherited_round,
                )

        except Exception as exc:
            await _save_provider_failure_logs(stage_run_id, exc)
            if stage_run_id is not None:
                await _mark_stage_run_failed(
                    stage_run_id,
                    _ui_error(exc),
                )
            yield sse(
                "error",
                message=_ui_error(exc),
            )

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "http://localhost:3000",
        },
    )


# ── POST /ideas/{idea_id}/decide ─────────────────────────────

@router.post(
    "/{idea_id}/decide",
    response_model=RunResponse,
    summary="Submit human decision (reviewer/admin only)",
)
async def decide_on_evaluation(
    idea_id: uuid.UUID,
    body: DecideRequest,
    current_user: ReviewerOrAdminUser,   # Priority #2: فقط reviewer/admin
    request: Request,
) -> RunResponse:
    """
    الـ reviewer يُرسل قراره → graph يستأنف من interrupt().

    Command(resume=value):
        يُرسل الـ value إلى interrupt() في human_approval_node
        graph يكمل من حيث توقف
    """
    rls_ctx = get_rls_context(current_user)
    graph = request.app.state.evaluator_graph

    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        assert_not_idea_owner(idea, current_user)
        await _screen_reviewer_comment(
            body.comment, idea_id=idea_id, db=db
        )

        if not idea.langgraph_thread_id:
            raise HTTPException(
                status_code=400,
                detail="No active evaluation found for this idea",
            )

        thread_id = idea.langgraph_thread_id

        # تحقق أن الـ graph فعلاً في انتظار موافقة
        config = {"configurable": {"thread_id": thread_id}}
        state_snapshot = await graph.aget_state(config)
        if not state_snapshot.next:
            raise HTTPException(
                status_code=400,
                detail="Evaluation is not awaiting approval",
            )

        stage_run = await _claim_stage_run_for_decision(
            db,
            idea_id=idea_id,
            stage=IdeaStage.EVALUATION.value,
            stage_run_id=_thread_id_as_uuid(thread_id),
        )
        stage_run_id = stage_run.id
        pre_output = dict(stage_run.agent_output or {})

        # Validate inside the claim's transaction: a 400 here rolls back 'deciding'
        if body.decision == ApprovalDecision.EDITED and not (body.comment or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Edit requires a non-empty comment (reviewer feedback)",
            )

        override_payload = _require_override_comment(
            stage=IdeaStage.EVALUATION.value,
            decision=body.decision,
            comment=body.comment,
            agent_output=pre_output,
        )

    try:
        result = await graph.ainvoke(
            Command(resume={
                "decision": body.decision.value,
                "comment":  body.comment,
            }),
            config=config,
        )
    except Exception:
        await _mark_stage_run_failed(stage_run_id, "graph resume failed after claim")
        raise

    rls_ctx = get_rls_context(current_user)
    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if body.decision == ApprovalDecision.APPROVED:
            to_stage = IdeaStage.MARKET_ANALYSIS.value
            new_status = "approved"
            msg = (
                "Evaluation overridden — moving to market analysis."
                if override_payload
                else "Idea approved! Moving to market analysis."
            )
        elif body.decision == ApprovalDecision.REJECTED:
            to_stage = IdeaStage.REJECTED.value
            new_status = "rejected"
            msg = "Idea rejected."
        else:
            to_stage = IdeaStage.EVALUATION.value
            new_status = "edited"
            msg = "Edit requested. Re-run evaluation with reviewer feedback."
        await advance_stage(
            db,
            idea_id=idea_id,
            from_stage=IdeaStage.EVALUATION.value,
            to_stage=to_stage,
            actor_id=current_user.id,
            actor_role=current_user.role,
        )

        stage_run = (await db.execute(
            select(StageRun).where(StageRun.id == stage_run_id)
        )).scalar_one_or_none()
        if stage_run:
            stage_run.status = new_status
            agent_out = {}
            if result.get("evaluation"):
                agent_out["evaluation"] = result["evaluation"]
            if result.get("market_analysis"):
                agent_out["market_analysis"] = result["market_analysis"]
            if body.decision == ApprovalDecision.EDITED:
                agent_out["reviewer_feedback"] = body.comment.strip()
            if agent_out:
                stage_run.agent_output = agent_out

            edit_payload = None
            if body.decision == ApprovalDecision.EDITED:
                edit_payload = {"feedback": body.comment.strip()}
            elif override_payload:
                edit_payload = override_payload

            await _add_approval_exclusive(
                db,
                stage_run_id=stage_run.id,
                idea_id=idea_id,
                decided_by=current_user.id,
                decision=body.decision.value,
                comment=body.comment or None,
                edit_payload=edit_payload,
            )

    return RunResponse(
        stage_run_id=stage_run_id,
        thread_id=thread_id,
        status=new_status,
        evaluation=result.get("evaluation"),
        market_analysis=result.get("market_analysis"),
        message=msg,
    )


# ── POST /ideas/{idea_id}/market-decide ───────────────────────

@router.post(
    "/{idea_id}/market-decide",
    response_model=RunResponse,
    summary="Submit market analysis decision (reviewer/admin only)",
)
async def decide_on_market(
    idea_id: uuid.UUID,
    body: DecideRequest,
    current_user: ReviewerOrAdminUser,
    request: Request,
) -> RunResponse:
    """
    نفس بنية decide_on_evaluation بالضبط.
    الفرق:
    - يستخدم market_graph
    - عند الموافقة: ينقل الفكرة إلى مرحلة business_case
    """
    rls_ctx = get_rls_context(current_user)
    graph = request.app.state.market_graph

    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        assert_not_idea_owner(idea, current_user)
        await _screen_reviewer_comment(
            body.comment, idea_id=idea_id, db=db
        )

        if idea.current_stage != IdeaStage.MARKET_ANALYSIS.value:
            raise HTTPException(
                status_code=400,
                detail=f"Idea is in '{idea.current_stage}', expected 'market_analysis'",
            )

        if not idea.langgraph_thread_id:
            raise HTTPException(
                status_code=400,
                detail="No active market analysis found for this idea",
            )

        thread_id = idea.langgraph_thread_id
        config = {"configurable": {"thread_id": thread_id}}
        state_snapshot = await graph.aget_state(config)
        if not state_snapshot.next:
            raise HTTPException(
                status_code=400,
                detail="Market analysis is not awaiting approval",
            )

        stage_run = await _claim_stage_run_for_decision(
            db,
            idea_id=idea_id,
            stage=IdeaStage.MARKET_ANALYSIS.value,
            stage_run_id=_thread_id_as_uuid(thread_id),
        )
        stage_run_id = stage_run.id
        pre_output = dict(stage_run.agent_output or {})

        # Validate inside the claim's transaction: a 400 here rolls back 'deciding'
        if body.decision == ApprovalDecision.EDITED and not (body.comment or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Edit requires a non-empty comment (reviewer feedback)",
            )

        override_payload = _require_override_comment(
            stage=IdeaStage.MARKET_ANALYSIS.value,
            decision=body.decision,
            comment=body.comment,
            agent_output=pre_output,
        )

    try:
        result = await graph.ainvoke(
            Command(resume={
                "decision": body.decision.value,
                "comment":  body.comment,
            }),
            config=config,
        )
    except Exception:
        await _mark_stage_run_failed(stage_run_id, "graph resume failed after claim")
        raise

    rls_ctx = get_rls_context(current_user)
    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if body.decision == ApprovalDecision.APPROVED:
            to_stage = IdeaStage.BUSINESS_CASE.value
            new_status = "approved"
            msg = (
                "Market overridden — moving to business case."
                if override_payload
                else "Market analysis approved! Moving to business case."
            )
        elif body.decision == ApprovalDecision.REJECTED:
            to_stage = IdeaStage.REJECTED.value
            new_status = "rejected"
            msg = "Market analysis rejected."
        else:
            to_stage = IdeaStage.MARKET_ANALYSIS.value
            new_status = "edited"
            msg = "Edit requested. Re-run market analysis with reviewer feedback."
        await advance_stage(
            db,
            idea_id=idea_id,
            from_stage=IdeaStage.MARKET_ANALYSIS.value,
            to_stage=to_stage,
            actor_id=current_user.id,
            actor_role=current_user.role,
        )

        stage_run = (await db.execute(
            select(StageRun).where(StageRun.id == stage_run_id)
        )).scalar_one_or_none()
        if stage_run:
            stage_run.status = new_status
            agent_out = {}
            if result.get("evaluation"):
                agent_out["evaluation"] = result["evaluation"]
            if result.get("market_analysis"):
                agent_out["market_analysis"] = result["market_analysis"]
            if result.get("business_case"):
                agent_out["business_case"] = result["business_case"]
            if body.decision == ApprovalDecision.EDITED:
                agent_out["reviewer_feedback"] = body.comment.strip()
            if agent_out:
                stage_run.agent_output = agent_out

            edit_payload = None
            if body.decision == ApprovalDecision.EDITED:
                edit_payload = {"feedback": body.comment.strip()}
            elif override_payload:
                edit_payload = override_payload

            await _add_approval_exclusive(
                db,
                stage_run_id=stage_run.id,
                idea_id=idea_id,
                decided_by=current_user.id,
                decision=body.decision.value,
                comment=body.comment or None,
                edit_payload=edit_payload,
            )

    return RunResponse(
        stage_run_id=stage_run_id,
        thread_id=thread_id,
        status=new_status,
        evaluation=result.get("evaluation"),
        market_analysis=result.get("market_analysis"),
        business_case=result.get("business_case"),
        message=msg,
    )


# ── POST /ideas/{idea_id}/business-decide ─────────────────────

@router.post(
    "/{idea_id}/business-decide",
    response_model=RunResponse,
    summary="Submit business case decision (reviewer/admin only)",
)
async def decide_on_business_case(
    idea_id: uuid.UUID,
    body: DecideRequest,
    current_user: ReviewerOrAdminUser,
    request: Request,
) -> RunResponse:
    """موافقة على Business Case → critic (ليس venture_ready مباشرة)."""
    rls_ctx = get_rls_context(current_user)
    graph = request.app.state.business_case_graph

    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        assert_not_idea_owner(idea, current_user)
        await _screen_reviewer_comment(
            body.comment, idea_id=idea_id, db=db
        )

        if idea.current_stage != IdeaStage.BUSINESS_CASE.value:
            raise HTTPException(
                status_code=400,
                detail=f"Idea is in '{idea.current_stage}', expected 'business_case'",
            )

        if not idea.langgraph_thread_id:
            raise HTTPException(
                status_code=400,
                detail="No active business case found for this idea",
            )

        thread_id = idea.langgraph_thread_id
        config = {"configurable": {"thread_id": thread_id}}
        state_snapshot = await graph.aget_state(config)
        if not state_snapshot.next:
            raise HTTPException(
                status_code=400,
                detail="Business case is not awaiting approval",
            )

        stage_run = await _claim_stage_run_for_decision(
            db,
            idea_id=idea_id,
            stage=IdeaStage.BUSINESS_CASE.value,
            stage_run_id=_thread_id_as_uuid(thread_id),
        )
        stage_run_id = stage_run.id
        pre_output = dict(stage_run.agent_output or {})

        # Validate inside the claim's transaction: a 400 here rolls back 'deciding'
        if body.decision == ApprovalDecision.EDITED and not (body.comment or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Edit requires a non-empty comment (reviewer feedback)",
            )

        override_payload = _require_override_comment(
            stage=IdeaStage.BUSINESS_CASE.value,
            decision=body.decision,
            comment=body.comment,
            agent_output=pre_output,
        )

    try:
        result = await graph.ainvoke(
            Command(resume={
                "decision": body.decision.value,
                "comment":  body.comment,
            }),
            config=config,
        )
    except Exception:
        await _mark_stage_run_failed(stage_run_id, "graph resume failed after claim")
        raise

    rls_ctx = get_rls_context(current_user)
    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if body.decision == ApprovalDecision.APPROVED:
            to_stage = IdeaStage.CRITIC.value
            new_status = "approved"
            msg = (
                "Business case overridden — moving to critic review."
                if override_payload
                else "Business case approved! Moving to critic review."
            )
        elif body.decision == ApprovalDecision.REJECTED:
            to_stage = IdeaStage.REJECTED.value
            new_status = "rejected"
            msg = "Business case rejected."
        else:
            to_stage = IdeaStage.BUSINESS_CASE.value
            new_status = "edited"
            msg = "Edit requested. Re-run business case with reviewer feedback."
        await advance_stage(
            db,
            idea_id=idea_id,
            from_stage=IdeaStage.BUSINESS_CASE.value,
            to_stage=to_stage,
            actor_id=current_user.id,
            actor_role=current_user.role,
        )

        stage_run = (await db.execute(
            select(StageRun).where(StageRun.id == stage_run_id)
        )).scalar_one_or_none()
        if stage_run:
            stage_run.status = new_status
            agent_out = {}
            if result.get("evaluation"):
                agent_out["evaluation"] = result["evaluation"]
            if result.get("market_analysis"):
                agent_out["market_analysis"] = result["market_analysis"]
            if result.get("business_case"):
                agent_out["business_case"] = result["business_case"]
            if body.decision == ApprovalDecision.EDITED:
                agent_out["reviewer_feedback"] = body.comment.strip()
            if agent_out:
                stage_run.agent_output = agent_out

            edit_payload = None
            if body.decision == ApprovalDecision.EDITED:
                edit_payload = {"feedback": body.comment.strip()}
            elif override_payload:
                edit_payload = override_payload

            await _add_approval_exclusive(
                db,
                stage_run_id=stage_run.id,
                idea_id=idea_id,
                decided_by=current_user.id,
                decision=body.decision.value,
                comment=body.comment or None,
                edit_payload=edit_payload,
            )

    return RunResponse(
        stage_run_id=stage_run_id,
        thread_id=thread_id,
        status=new_status,
        evaluation=result.get("evaluation"),
        market_analysis=result.get("market_analysis"),
        business_case=result.get("business_case"),
        message=msg,
    )


# ── POST /ideas/{idea_id}/critic-decide ───────────────────────

@router.post(
    "/{idea_id}/critic-decide",
    response_model=RunResponse,
    summary="Submit critic decision (reviewer/admin only)",
)
async def decide_on_critic(
    idea_id: uuid.UUID,
    body: DecideRequest,
    current_user: ReviewerOrAdminUser,
    request: Request,
) -> RunResponse:
    """
    Critic gate:
      approved  → venture_ready
      rejected  → rejected
      edited    → stay on critic (re-run with feedback)
      send_back → earlier stage with Critic findings as feedback
    """
    rls_ctx = get_rls_context(current_user)
    graph = request.app.state.critic_graph

    if body.decision == ApprovalDecision.EDITED and not (body.comment or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Edit requires a non-empty comment (reviewer feedback)",
        )
    if body.decision == ApprovalDecision.SEND_BACK:
        if not (body.comment or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Send-back requires a non-empty comment",
            )
        if not is_valid_send_back_target(body.send_back_to):
            raise HTTPException(
                status_code=400,
                detail=(
                    "send_back_to must be one of: "
                    + ", ".join(sorted(SEND_BACK_TARGETS))
                ),
            )

    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        assert_not_idea_owner(idea, current_user)
        await _screen_reviewer_comment(
            body.comment, idea_id=idea_id, db=db
        )

        if idea.current_stage != IdeaStage.CRITIC.value:
            raise HTTPException(
                status_code=400,
                detail=f"Idea is in '{idea.current_stage}', expected 'critic'",
            )

        if not idea.langgraph_thread_id:
            raise HTTPException(
                status_code=400,
                detail="No active critic run found for this idea",
            )

        thread_id = idea.langgraph_thread_id
        config = {"configurable": {"thread_id": thread_id}}
        state_snapshot = await graph.aget_state(config)
        if not state_snapshot.next:
            raise HTTPException(
                status_code=400,
                detail="Critic is not awaiting approval",
            )

        stage_run = await _claim_stage_run_for_decision(
            db,
            idea_id=idea_id,
            stage=IdeaStage.CRITIC.value,
            stage_run_id=_thread_id_as_uuid(thread_id),
        )
        stage_run_id = stage_run.id
        pre_output = dict(stage_run.agent_output or {})

        # Validate inside the claim's transaction: a 400 here rolls back 'deciding'
        # Override check before graph resume (Approve vs revise/kill)
        override_payload = _require_override_comment(
            stage=IdeaStage.CRITIC.value,
            decision=body.decision,
            comment=body.comment,
            agent_output=pre_output,
        )

    try:
        result = await graph.ainvoke(
            Command(resume={
                "decision": body.decision.value,
                "comment": body.comment,
                "send_back_to": body.send_back_to,
            }),
            config=config,
        )
    except Exception:
        await _mark_stage_run_failed(stage_run_id, "graph resume failed after claim")
        raise

    critique = result.get("critique") or {}
    send_back_feedback: str | None = None
    send_back_to: str | None = None

    if body.decision == ApprovalDecision.APPROVED:
        to_stage = IdeaStage.VENTURE_READY.value
        new_status = StageRunStatus.APPROVED.value
        msg = (
            "Critic overridden — approved to venture-ready."
            if override_payload
            else "Critic review approved! Idea is venture-ready."
        )
    elif body.decision == ApprovalDecision.REJECTED:
        to_stage = IdeaStage.REJECTED.value
        new_status = StageRunStatus.REJECTED.value
        msg = "Critic review rejected the idea."
    elif body.decision == ApprovalDecision.SEND_BACK:
        send_back_to = body.send_back_to
        assert send_back_to is not None
        to_stage = send_back_to
        new_status = StageRunStatus.SENT_BACK.value
        send_back_feedback = compose_send_back_feedback(
            critique=critique if isinstance(critique, dict) else {},
            reviewer_comment=body.comment,
            target_stage=send_back_to,
        )
        msg = f"Sent back to {send_back_to} with Critic feedback."
    else:
        to_stage = IdeaStage.CRITIC.value
        new_status = StageRunStatus.EDITED.value
        msg = "Edit requested. Re-run critic with reviewer feedback."

    rls_ctx = get_rls_context(current_user)
    async with get_db_session(rls_ctx) as db:
        await advance_stage(
            db,
            idea_id=idea_id,
            from_stage=IdeaStage.CRITIC.value,
            to_stage=to_stage,
            actor_id=current_user.id,
            actor_role=current_user.role,
        )

        stage_run = (await db.execute(
            select(StageRun).where(StageRun.id == stage_run_id)
        )).scalar_one_or_none()
        if stage_run:
            stage_run.status = new_status
            agent_out: dict = {}
            if result.get("evaluation"):
                agent_out["evaluation"] = result["evaluation"]
            if result.get("market_analysis"):
                agent_out["market_analysis"] = result["market_analysis"]
            if result.get("business_case"):
                agent_out["business_case"] = result["business_case"]
            if result.get("critique"):
                agent_out["critique"] = result["critique"]
            if body.decision == ApprovalDecision.EDITED:
                agent_out["reviewer_feedback"] = body.comment.strip()
            if body.decision == ApprovalDecision.SEND_BACK and send_back_feedback:
                agent_out["send_back_to"] = send_back_to
                agent_out["send_back_feedback"] = send_back_feedback
            if agent_out:
                stage_run.agent_output = agent_out

            edit_payload = None
            if body.decision == ApprovalDecision.EDITED:
                edit_payload = {"feedback": body.comment.strip()}
            elif body.decision == ApprovalDecision.SEND_BACK:
                edit_payload = {
                    "action": "send_back",
                    "send_back_to": send_back_to,
                    "critic_recommendation": (
                        critique.get("recommendation")
                        if isinstance(critique, dict)
                        else None
                    ),
                    "feedback": send_back_feedback,
                }
            elif override_payload:
                edit_payload = override_payload

            await _add_approval_exclusive(
                db,
                stage_run_id=stage_run.id,
                idea_id=idea_id,
                decided_by=current_user.id,
                decision=body.decision.value,
                comment=body.comment or None,
                edit_payload=edit_payload,
            )

            stale_marked: list[str] = []
            if body.decision == ApprovalDecision.SEND_BACK and send_back_to:
                stale_marked = await _mark_downstream_stale(
                    db,
                    idea_id=idea_id,
                    target_stage=send_back_to,
                    exclude_run_id=stage_run.id,
                )

            # Audit: IDs + stage transition only (no free-text feedback)
            await db.execute(
                text(
                    """
                    INSERT INTO audit_logs
                        (actor_user_id, event_type, idea_id, stage_run_id, meta)
                    VALUES
                        (:actor_id, :event_type, :idea_id, :stage_run_id, CAST(:meta AS jsonb))
                    """
                ),
                {
                    "actor_id": str(current_user.id),
                    "event_type": "approval_decided",
                    "idea_id": str(idea_id),
                    "stage_run_id": str(stage_run.id),
                    "meta": json.dumps(
                        sanitize_audit_meta(
                            {
                                "decision": body.decision.value,
                                "from_stage": IdeaStage.CRITIC.value,
                                "to_stage": to_stage,
                                "send_back": body.decision == ApprovalDecision.SEND_BACK,
                                "override": bool(override_payload),
                                "stale_stages": stale_marked,
                            }
                        )
                    ),
                },
            )

    return RunResponse(
        stage_run_id=stage_run_id,
        thread_id=thread_id,
        status=new_status,
        evaluation=result.get("evaluation"),
        market_analysis=result.get("market_analysis"),
        business_case=result.get("business_case"),
        critique=result.get("critique"),
        message=msg,
        send_back_to=send_back_to,
        send_back_feedback=send_back_feedback,
    )


# ── GET /ideas/{idea_id}/critic-stream (SSE) ──────────────────

@router.get(
    "/{idea_id}/critic-stream",
    summary="Stream critic review progress via SSE",
)
async def critic_stream(
    idea_id: uuid.UUID,
    request: Request,
    token: str = Query(..., description="JWT token"),
    feedback: str | None = Query(None, description="Reviewer feedback for edit→re-run"),
):
    """Stage gate: current_stage يجب أن يكون critic."""
    current_user = await get_user_from_token_string(token)
    rls_ctx = get_rls_context(current_user)
    graph   = request.app.state.critic_graph

    def sse(event_type: str, **data) -> str:
        payload = json.dumps({"type": event_type, **data})
        return f"data: {payload}\n\n"

    async def generate():
        stage_run_id: uuid.UUID | None = None
        try:
            yield sse("connected", message="Connected to critic stream")

            async with get_db_session(rls_ctx) as db:
                idea = (await db.execute(
                    select(Idea).where(Idea.id == idea_id)
                )).scalar_one_or_none()

                if idea is None:
                    yield sse("error", message="Idea not found")
                    return

                if idea.current_stage != IdeaStage.CRITIC.value:
                    yield sse("error", message=f"Idea is in '{idea.current_stage}', expected 'critic'")
                    return

                from sqlalchemy import desc

                async def _last_output(stage: str, key: str):
                    run = (await db.execute(
                        select(StageRun).where(
                            StageRun.idea_id == idea_id,
                            StageRun.stage == stage,
                            StageRun.status == StageRunStatus.APPROVED.value,
                        ).order_by(desc(StageRun.started_at))
                    )).scalars().first()
                    if run and run.agent_output:
                        return run.agent_output.get(key)
                    return None

                evaluation_data = await _last_output(IdeaStage.EVALUATION.value, "evaluation")
                market_data     = await _last_output(IdeaStage.MARKET_ANALYSIS.value, "market_analysis")
                business_data   = await _last_output(IdeaStage.BUSINESS_CASE.value, "business_case")
                owner_answers_data, owner_price_data = await _load_owner_context(db, idea_id)

                prev_count = (await db.execute(
                    select(func.count()).select_from(StageRun).where(
                        StageRun.idea_id == idea_id,
                        StageRun.stage == IdeaStage.CRITIC.value,
                    )
                )).scalar_one()

                stage_run = StageRun(
                    idea_id=idea_id,
                    stage=IdeaStage.CRITIC.value,
                    run_number=int(prev_count) + 1,
                    status=StageRunStatus.RUNNING.value,
                )
                db.add(stage_run)
                await db.flush()
                stage_run_id = stage_run.id
                idea_title   = idea.title
                idea_desc    = idea.description
                await bind_thread(
                    db,
                    idea_id=idea_id,
                    thread_id=str(stage_run_id),
                    actor_id=current_user.id,
                    actor_role=current_user.role,
                )

            yield sse(
                "started",
                message=(
                    "Re-running critic with reviewer feedback"
                    if feedback and feedback.strip()
                    else "Critic review started"
                ),
                stage_run_id=str(stage_run_id),
            )
            yield sse("llm_started", message="Critically reviewing pipeline outputs... 🔎")

            config = {"configurable": {"thread_id": str(stage_run_id)}}
            initial_state = {
                "idea_id":           str(idea_id),
                "owner_id":          str(current_user.id),
                "stage_run_id":      str(stage_run_id),
                "title":             idea_title,
                "description":       idea_desc,
                "evaluation":        evaluation_data,
                "market_analysis":   market_data,
                "business_case":     business_data,
                "reviewer_feedback": (feedback.strip() if feedback else None),
                "owner_answers":     owner_answers_data,
                "owner_stated_price_eur": owner_price_data,
                "critique":          None,
                "llm_call_log":      None,
                "human_decision":    None,
                "human_comment":     None,
                "error":             None,
                "langfuse_trace_id": None,
            }

            result = await graph.ainvoke(initial_state, config=config)

            if result.get("llm_call_log"):
                await _save_llm_call_log(result["llm_call_log"])
                log = result["llm_call_log"]
                yield sse("llm_complete",
                          provider=log["provider"],
                          model=log["model"],
                          latency_ms=log["latency_ms"])

            if result.get("critique"):
                await _persist_agent_output(stage_run_id, {"critique": result["critique"]})

            state_snapshot = await graph.aget_state(config)
            is_interrupted  = len(state_snapshot.next) > 0

            if is_interrupted:
                yield sse(
                    "awaiting_approval",
                    message="Critic review complete! Awaiting reviewer approval. ✅",
                    critique=result.get("critique"),
                    thread_id=str(stage_run_id),
                    stage_run_id=str(stage_run_id),
                )
            else:
                yield sse("complete", critique=result.get("critique"))

        except Exception as exc:
            await _save_provider_failure_logs(stage_run_id, exc)
            if stage_run_id is not None:
                await _mark_stage_run_failed(
                    stage_run_id,
                    _ui_error(exc),
                )
            yield sse(
                "error",
                message=_ui_error(exc),
            )

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "http://localhost:3000",
        },
    )


# ── GET /ideas/{idea_id}/business-stream (SSE) ────────────────

@router.get(
    "/{idea_id}/business-stream",
    summary="Stream business case progress via SSE",
)
async def business_stream(
    idea_id: uuid.UUID,
    request: Request,
    token: str = Query(..., description="JWT token"),
    feedback: str | None = Query(None, description="Reviewer feedback for edit→re-run"),
):
    """
    Stage gate: current_stage يجب أن يكون business_case
    (بعد موافقة Market Analysis).
    """
    current_user = await get_user_from_token_string(token)
    rls_ctx = get_rls_context(current_user)
    graph   = request.app.state.business_case_graph

    def sse(event_type: str, **data) -> str:
        payload = json.dumps({"type": event_type, **data})
        return f"data: {payload}\n\n"

    async def generate():
        nonlocal feedback
        stage_run_id: uuid.UUID | None = None
        try:
            yield sse("connected", message="Connected to business case stream")

            async with get_db_session(rls_ctx) as db:
                idea = (await db.execute(
                    select(Idea).where(Idea.id == idea_id)
                )).scalar_one_or_none()

                if idea is None:
                    yield sse("error", message="Idea not found")
                    return

                if idea.current_stage != IdeaStage.BUSINESS_CASE.value:
                    yield sse("error", message=f"Idea is in '{idea.current_stage}', expected 'business_case'")
                    return

                from sqlalchemy import desc

                # Context من الوكيلين السابقين
                last_eval_run = (await db.execute(
                    select(StageRun).where(
                        StageRun.idea_id == idea_id,
                        StageRun.stage == IdeaStage.EVALUATION.value,
                        StageRun.status == StageRunStatus.APPROVED.value,
                    ).order_by(desc(StageRun.started_at))
                )).scalars().first()

                last_market_run = (await db.execute(
                    select(StageRun).where(
                        StageRun.idea_id == idea_id,
                        StageRun.stage == IdeaStage.MARKET_ANALYSIS.value,
                        StageRun.status == StageRunStatus.APPROVED.value,
                    ).order_by(desc(StageRun.started_at))
                )).scalars().first()

                evaluation_data = None
                if last_eval_run and last_eval_run.agent_output:
                    evaluation_data = last_eval_run.agent_output.get("evaluation")

                market_data = None
                if last_market_run and last_market_run.agent_output:
                    market_data = last_market_run.agent_output.get("market_analysis")

                owner_answers_data, owner_price_data = await _load_owner_context(db, idea_id)

                prev_count = (await db.execute(
                    select(func.count()).select_from(StageRun).where(
                        StageRun.idea_id == idea_id,
                        StageRun.stage == IdeaStage.BUSINESS_CASE.value,
                    )
                )).scalar_one()

                # send-back feedback lives on the approval; don't rely on the browser passing it
                if not (feedback and feedback.strip()):
                    feedback = await _pending_send_back_feedback(db, idea_id, IdeaStage.BUSINESS_CASE.value)

                stage_run = StageRun(
                    idea_id=idea_id,
                    stage=IdeaStage.BUSINESS_CASE.value,
                    run_number=int(prev_count) + 1,
                    status=StageRunStatus.RUNNING.value,
                )
                db.add(stage_run)
                await db.flush()
                stage_run_id = stage_run.id
                idea_title   = idea.title
                idea_desc    = idea.description
                await bind_thread(
                    db,
                    idea_id=idea_id,
                    thread_id=str(stage_run_id),
                    actor_id=current_user.id,
                    actor_role=current_user.role,
                )

            yield sse(
                "started",
                message=(
                    "Re-running business case with reviewer feedback"
                    if feedback and feedback.strip()
                    else "Business case pipeline started"
                ),
                stage_run_id=str(stage_run_id),
            )
            yield sse("llm_started", message="Building financial business case... 💼")

            config = {"configurable": {"thread_id": str(stage_run_id)}}
            initial_state = {
                "idea_id":           str(idea_id),
                "owner_id":          str(current_user.id),
                "viewer_id":         str(current_user.id),
                "viewer_role":       current_user.role,
                "stage_run_id":      str(stage_run_id),
                "title":             idea_title,
                "description":       idea_desc,
                "evaluation":        evaluation_data,
                "market_analysis":   market_data,
                "owner_answers":     owner_answers_data,
                "owner_stated_price_eur": owner_price_data,
                "reviewer_feedback": (feedback.strip() if feedback else None),
                "business_case":     None,
                "llm_call_log":      None,
                "human_decision":    None,
                "human_comment":     None,
                "error":             None,
                "langfuse_trace_id": None,
            }

            result = await graph.ainvoke(initial_state, config=config)

            if result.get("llm_call_log"):
                await _save_llm_call_log(result["llm_call_log"])
                log = result["llm_call_log"]
                yield sse("llm_complete",
                          provider=log["provider"],
                          model=log["model"],
                          latency_ms=log["latency_ms"])

            if result.get("business_case"):
                await _persist_agent_output(stage_run_id, {"business_case": result["business_case"]})

            state_snapshot = await graph.aget_state(config)
            is_interrupted  = len(state_snapshot.next) > 0

            if is_interrupted:
                yield sse(
                    "awaiting_approval",
                    message="Business case complete! Awaiting reviewer approval. ✅",
                    business_case=result.get("business_case"),
                    thread_id=str(stage_run_id),
                    stage_run_id=str(stage_run_id),
                )
            else:
                yield sse("complete", business_case=result.get("business_case"))

        except Exception as exc:
            await _save_provider_failure_logs(stage_run_id, exc)
            if stage_run_id is not None:
                await _mark_stage_run_failed(
                    stage_run_id,
                    _ui_error(exc),
                )
            yield sse(
                "error",
                message=_ui_error(exc),
            )

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "http://localhost:3000",
        },
    )


# ── GET /ideas/{idea_id}/market-stream (SSE) ─────────────────

@router.get(
    "/{idea_id}/market-stream",
    summary="Stream market analysis progress via SSE",
)
async def market_stream(
    idea_id: uuid.UUID,
    request: Request,
    token: str = Query(..., description="JWT token"),
    feedback: str | None = Query(None, description="Reviewer feedback for edit→re-run"),
):
    """
    نفس بنية evaluate-stream بالضبط.

    الفرق الوحيد:
    - يتحقق أن الفكرة في مرحلة 'market_analysis'
    - يستخدم market_graph بدلاً من evaluator_graph
    - يمرر نتيجة التقييم السابق للـ initial_state
    """
    current_user = await get_user_from_token_string(token)
    rls_ctx      = get_rls_context(current_user)
    graph        = request.app.state.market_graph

    def sse(event_type: str, **data) -> str:
        payload = json.dumps({"type": event_type, **data})
        return f"data: {payload}\n\n"

    async def generate():
        nonlocal feedback
        stage_run_id: uuid.UUID | None = None
        try:
            yield sse("connected", message="Connected to market analysis stream")

            async with get_db_session(rls_ctx) as db:
                idea = (await db.execute(
                    select(Idea).where(Idea.id == idea_id)
                )).scalar_one_or_none()

                if idea is None:
                    yield sse("error", message="Idea not found")
                    return

                # بعد Approve للتقييم، current_stage يصبح market_analysis
                if idea.current_stage != IdeaStage.MARKET_ANALYSIS.value:
                    yield sse("error", message=f"Idea is in '{idea.current_stage}', expected 'market_analysis'")
                    return

                # جلب نتيجة التقييم السابق من آخر StageRun مكتمل
                from sqlalchemy import desc
                last_eval_run = (await db.execute(
                    select(StageRun).where(
                        StageRun.idea_id == idea_id,
                        StageRun.stage == IdeaStage.EVALUATION.value,
                        StageRun.status == StageRunStatus.APPROVED.value,
                    ).order_by(desc(StageRun.started_at))
                )).scalars().first()

                # agent_output هو JSONB يحتوي نتائج الـ agent (evaluation, market_analysis, etc.)
                evaluation_data = None
                if last_eval_run and last_eval_run.agent_output:
                    evaluation_data = last_eval_run.agent_output.get("evaluation")

                owner_answers_data, owner_price_data = await _load_owner_context(db, idea_id)

                prev_count = (await db.execute(
                    select(func.count()).select_from(StageRun).where(
                        StageRun.idea_id == idea_id,
                        StageRun.stage == IdeaStage.MARKET_ANALYSIS.value,
                    )
                )).scalar_one()

                # send-back feedback lives on the approval; don't rely on the browser passing it
                if not (feedback and feedback.strip()):
                    feedback = await _pending_send_back_feedback(db, idea_id, IdeaStage.MARKET_ANALYSIS.value)

                stage_run = StageRun(
                    idea_id=idea_id,
                    stage=IdeaStage.MARKET_ANALYSIS.value,
                    run_number=int(prev_count) + 1,
                    status=StageRunStatus.RUNNING.value,
                )
                db.add(stage_run)
                await db.flush()
                stage_run_id  = stage_run.id
                idea_title    = idea.title
                idea_desc     = idea.description
                await bind_thread(
                    db,
                    idea_id=idea_id,
                    thread_id=str(stage_run_id),
                    actor_id=current_user.id,
                    actor_role=current_user.role,
                )

            yield sse(
                "started",
                message=(
                    "Re-running market analysis with reviewer feedback"
                    if feedback and feedback.strip()
                    else "Market analysis pipeline started"
                ),
                stage_run_id=str(stage_run_id),
            )
            yield sse("llm_started", message="Analyzing market opportunity... 📊")

            config = {"configurable": {"thread_id": str(stage_run_id)}}
            initial_state = {
                "idea_id":           str(idea_id),
                "owner_id":          str(current_user.id),
                "stage_run_id":      str(stage_run_id),
                "title":             idea_title,
                "description":       idea_desc,
                "evaluation":        evaluation_data,   # ← context من الـ Evaluator
                "reviewer_feedback": (feedback.strip() if feedback else None),
                "owner_answers":     owner_answers_data,
                "owner_stated_price_eur": owner_price_data,
                "market_analysis":   None,
                "llm_call_log":      None,
                "llm_call_log_extra": None,
                "human_decision":    None,
                "human_comment":     None,
                "error":             None,
                "langfuse_trace_id": None,
            }

            result = await graph.ainvoke(initial_state, config=config)

            # search-queries call + analysis call (كلاهما عبر الـ wrapper)
            if result.get("llm_call_log_extra"):
                await _save_llm_call_log(result["llm_call_log_extra"])
            if result.get("llm_call_log"):
                await _save_llm_call_log(result["llm_call_log"])
                log = result["llm_call_log"]
                yield sse("llm_complete",
                          provider=log["provider"],
                          model=log["model"],
                          latency_ms=log["latency_ms"],
                          tokens_in=log.get("tokens_in", 0),
                          tokens_out=log.get("tokens_out", 0))

            if result.get("market_analysis"):
                await _persist_agent_output(stage_run_id, {"market_analysis": result["market_analysis"]})

            state_snapshot = await graph.aget_state(config)
            is_interrupted  = len(state_snapshot.next) > 0

            if is_interrupted:
                yield sse(
                    "awaiting_approval",
                    message="Market analysis complete! Awaiting reviewer approval. ✅",
                    market_analysis=result.get("market_analysis"),
                    thread_id=str(stage_run_id),
                    stage_run_id=str(stage_run_id),
                )
            else:
                yield sse("complete", market_analysis=result.get("market_analysis"))

        except Exception as exc:
            await _save_provider_failure_logs(stage_run_id, exc)
            if stage_run_id is not None:
                await _mark_stage_run_failed(
                    stage_run_id,
                    _ui_error(exc),
                )
            yield sse(
                "error",
                message=_ui_error(exc),
            )

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "http://localhost:3000",
        },
    )


# ── GET /ideas/{idea_id}/evaluate-stream (SSE) ───────────────

@router.get(
    "/{idea_id}/evaluate-stream",
    summary="Stream evaluation progress via SSE",
)
async def evaluate_stream(
    idea_id: uuid.UUID,
    request: Request,
    token: str = Query(..., description="JWT token (EventSource can't send headers)"),
    feedback: str | None = Query(None, description="Reviewer feedback for edit→re-run"),
):
    """
    Server-Sent Events endpoint للتحديثات اللحظية.

    feedback (اختياري):
        يُمرَّر بعد decision=edited لإعادة التقييم مع ملاحظات المراجع.
    """
    # 1. التحقق من الـ token
    current_user = await get_user_from_token_string(token)
    rls_ctx       = get_rls_context(current_user)
    graph         = request.app.state.evaluator_graph

    def sse(event_type: str, **data) -> str:
        """يُنسّق SSE event كـ text/event-stream format."""
        payload = json.dumps({"type": event_type, **data})
        return f"data: {payload}\n\n"

    async def generate():
        nonlocal feedback
        stage_run_id: uuid.UUID | None = None
        try:
            yield sse("connected", message="Connected to evaluation stream")

            # 2. التحقق من الفكرة وإنشاء StageRun
            async with get_db_session(rls_ctx) as db:
                idea = (await db.execute(
                    select(Idea).where(Idea.id == idea_id)
                )).scalar_one_or_none()

                if idea is None:
                    yield sse("error", message="Idea not found")
                    return

                # بعد موافقة Intake، current_stage يصبح evaluation
                if idea.current_stage != IdeaStage.EVALUATION.value:
                    yield sse("error", message=f"Idea is in '{idea.current_stage}', expected 'evaluation'")
                    return

                # run_number يزيد مع كل edit → re-run
                prev_count = (await db.execute(
                    select(func.count()).select_from(StageRun).where(
                        StageRun.idea_id == idea_id,
                        StageRun.stage == IdeaStage.EVALUATION.value,
                    )
                )).scalar_one()

                # send-back feedback lives on the approval; don't rely on the browser passing it
                if not (feedback and feedback.strip()):
                    feedback = await _pending_send_back_feedback(db, idea_id, IdeaStage.EVALUATION.value)

                stage_run = StageRun(
                    idea_id=idea_id,
                    stage=IdeaStage.EVALUATION.value,
                    run_number=int(prev_count) + 1,
                    status=StageRunStatus.RUNNING.value,
                )
                db.add(stage_run)
                await db.flush()
                stage_run_id = stage_run.id
                await bind_thread(
                    db,
                    idea_id=idea_id,
                    thread_id=str(stage_run_id),
                    actor_id=current_user.id,
                    actor_role=current_user.role,
                )
                idea_title       = idea.title
                idea_description = idea.description
                owner_answers_data, owner_price_data = await _load_owner_context(db, idea_id)

            started_msg = (
                "Re-evaluation with reviewer feedback started"
                if feedback and feedback.strip()
                else "Evaluation pipeline started"
            )
            yield sse("started", message=started_msg, stage_run_id=str(stage_run_id))

            # 3. تشغيل الـ LLM
            yield sse("llm_started", message="AI is analyzing your idea... 🧠")

            config = {"configurable": {"thread_id": str(stage_run_id)}}
            initial_state = {
                "idea_id":            str(idea_id),
                "owner_id":           str(current_user.id),
                "viewer_id":          str(current_user.id),
                "viewer_role":        current_user.role,
                "stage_run_id":       str(stage_run_id),
                "title":              idea_title,
                "description":        idea_description,
                "reviewer_feedback":  (feedback.strip() if feedback else None),
                "owner_answers":      owner_answers_data,
                "owner_stated_price_eur": owner_price_data,
                "evaluation":         None,
                "llm_call_log":       None,
                "human_decision":     None,
                "human_comment":      None,
                "error":              None,
                "langfuse_trace_id":  None,
            }

            result = await graph.ainvoke(initial_state, config=config)

            # 4. حفظ LLM log
            if result.get("llm_call_log"):
                await _save_llm_call_log(result["llm_call_log"])
                log = result["llm_call_log"]
                yield sse("llm_complete",
                          provider=log["provider"],
                          model=log["model"],
                          latency_ms=log["latency_ms"])

            # 5. احفظ المخرجات قبل انتظار الموافقة (للـ refresh)
            if result.get("evaluation"):
                await _persist_agent_output(stage_run_id, {"evaluation": result["evaluation"]})

            # 6. تحقق من interrupt
            state_snapshot = await graph.aget_state(config)
            is_interrupted  = len(state_snapshot.next) > 0

            if is_interrupted:
                yield sse(
                    "awaiting_approval",
                    message="Evaluation complete! Awaiting reviewer approval. ✅",
                    evaluation=result.get("evaluation"),
                    thread_id=str(stage_run_id),
                    stage_run_id=str(stage_run_id),
                )
            else:
                yield sse("complete", evaluation=result.get("evaluation"))

        except Exception as exc:
            await _save_provider_failure_logs(stage_run_id, exc)
            if stage_run_id is not None:
                await _mark_stage_run_failed(
                    stage_run_id,
                    _ui_error(exc),
                )
            yield sse(
                "error",
                message=_ui_error(exc),
            )

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",   # لـ nginx: يمنع buffering
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "http://localhost:3000",
        },
    )


# ── GET /ideas/{idea_id}/costs ────────────────────────────────

@router.get(
    "/{idea_id}/costs",
    response_model=IdeaCostResponse,
    summary="Aggregate LLM cost and usage for an idea",
)
async def get_idea_costs(
    idea_id: uuid.UUID,
    current_user: CurrentUser,
) -> IdeaCostResponse:
    """
    Priority #4 — Operations:
    يجمّع llm_calls عبر stage_runs لفكرة واحدة.

    لماذا عبر stage_runs؟
        llm_calls لا تعرف idea_id مباشرة — الربط عبر stage_run_id.
        نتحقق أولاً أن المستخدم يرى الفكرة (RLS) ثم نجمّع التكاليف.
    """
    rls_ctx = get_rls_context(current_user)

    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        stage_runs = (await db.execute(
            select(StageRun).where(StageRun.idea_id == idea_id)
        )).scalars().all()

        run_ids = [sr.id for sr in stage_runs]
        stage_by_run = {sr.id: sr.stage for sr in stage_runs}

        if not run_ids:
            return IdeaCostResponse(
                idea_id=idea_id,
                total_calls=0,
                total_tokens_in=0,
                total_tokens_out=0,
                total_cost_eur=0.0,
                total_latency_ms=0,
                by_stage=[],
                calls=[],
                cost_is_estimated=True,
            )

        calls = (await db.execute(
            select(LlmCall)
            .where(LlmCall.stage_run_id.in_(run_ids))
            .order_by(LlmCall.called_at.asc())
        )).scalars().all()

    buckets: dict[str, dict] = {}
    call_rows: list[LlmCallRow] = []
    for call in calls:
        stage = stage_by_run.get(call.stage_run_id, "unknown")
        b = buckets.setdefault(stage, {
            "calls": 0,
            "tokens_in": 0,
            "tokens_out": 0,
            "cost_eur": 0.0,
            "latency_ms_total": 0,
            "providers": set(),
        })
        b["calls"] += 1
        b["tokens_in"] += int(call.tokens_in or 0)
        b["tokens_out"] += int(call.tokens_out or 0)
        b["cost_eur"] += float(call.cost_eur or 0)
        b["latency_ms_total"] += int(call.latency_ms or 0)
        b["providers"].add(call.provider)
        call_rows.append(
            LlmCallRow(
                id=call.id,
                stage=stage,
                provider=call.provider,
                model=call.model,
                status=call.status,
                latency_ms=int(call.latency_ms or 0),
                tokens_in=int(call.tokens_in or 0),
                tokens_out=int(call.tokens_out or 0),
                cost_eur=float(call.cost_eur or 0),
                error_message=(
                    brief_provider_reason(call.status, call.error_message, call.finish_reason, int(call.latency_ms or 0))
                    if call.error_message else None
                ),
                finish_reason=getattr(call, "finish_reason", None),
                is_mock=(call.provider == "mock" or call.model == "mock-v1"),
                called_at=call.called_at,
            )
        )

    by_stage = [
        StageCostBreakdown(
            stage=stage,
            calls=data["calls"],
            tokens_in=data["tokens_in"],
            tokens_out=data["tokens_out"],
            cost_eur=round(data["cost_eur"], 6),
            latency_ms_total=data["latency_ms_total"],
            providers=sorted(data["providers"]),
        )
        for stage, data in sorted(buckets.items())
    ]

    return IdeaCostResponse(
        idea_id=idea_id,
        total_calls=sum(s.calls for s in by_stage),
        total_tokens_in=sum(s.tokens_in for s in by_stage),
        total_tokens_out=sum(s.tokens_out for s in by_stage),
        total_cost_eur=round(sum(s.cost_eur for s in by_stage), 6),
        total_latency_ms=sum(s.latency_ms_total for s in by_stage),
        by_stage=by_stage,
        calls=call_rows,
        cost_is_estimated=True,
    )


# ── GET /ideas/{idea_id}/pipeline ─────────────────────────────

@router.get(
    "/{idea_id}/pipeline",
    response_model=PipelineResponse,
    summary="Load persisted pipeline outputs for an idea (refresh-safe)",
)
async def get_idea_pipeline(
    idea_id: uuid.UUID,
    current_user: CurrentUser,
) -> PipelineResponse:
    """
    يُعيد آخر StageRun لكل مرحلة + المخرجات المحفوظة في agent_output.
    يُستخدم بعد refresh لإعادة عرض اللوحات بدل الاعتماد على ذاكرة الـ stream فقط.
    """
    rls_ctx = get_rls_context(current_user)

    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()

        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        runs = (await db.execute(
            select(StageRun)
            .where(StageRun.idea_id == idea_id)
            .order_by(StageRun.started_at.desc())
        )).scalars().all()
        _, clarification_round = await _load_owner_answers(db, idea_id)

    # آخر run لكل stage
    latest: dict[str, StageRun] = {}
    for sr in runs:
        if sr.stage not in latest:
            latest[sr.stage] = sr

    stages = [
        StageSnapshot(
            stage=sr.stage,
            status=sr.status,
            run_number=sr.run_number,
            stage_run_id=sr.id,
            output=sr.agent_output,
            error_message=sr.error_message,
        )
        for sr in sorted(latest.values(), key=lambda x: x.started_at or x.stage)
    ]

    def _pick(stage: str, key: str) -> dict | None:
        sr = latest.get(stage)
        # لا نعرض مخرجات failed / stale / sent_back / rejected كأنها نتيجة حالية
        if sr is None or sr.status in _NON_DISPLAY_STATUSES:
            return None
        if sr.agent_output:
            val = sr.agent_output.get(key)
            return val if isinstance(val, dict) else None
        return None

    awaiting_stage = None
    for stage_name, sr in latest.items():
        if sr.status == StageRunStatus.RUNNING.value and sr.agent_output:
            awaiting_stage = stage_name
            break

    failed_stage = None
    failed_error = None
    current_sr = latest.get(idea.current_stage)
    if current_sr and current_sr.status == StageRunStatus.FAILED.value:
        failed_stage = current_sr.stage
        failed_error = current_sr.error_message or "Stage failed"

    stale_stages = sorted(
        {
            sr.stage
            for sr in latest.values()
            if sr.status == StageRunStatus.STALE.value
        }
    )

    intake_result = _pick(IdeaStage.INTAKE.value, "intake_result")
    # max عبر كل intake runs — آخر run الفاضي ما يرجع العدّاد لـ 0
    still_incomplete = bool(
        (intake_result or {}).get("still_incomplete")
        if isinstance(intake_result, dict)
        else False
    )

    return PipelineResponse(
        idea_id=idea_id,
        current_stage=idea.current_stage,
        stages=stages,
        intake_result=intake_result,
        evaluation=_pick(IdeaStage.EVALUATION.value, "evaluation"),
        market_analysis=_pick(IdeaStage.MARKET_ANALYSIS.value, "market_analysis"),
        business_case=_pick(IdeaStage.BUSINESS_CASE.value, "business_case"),
        critique=_pick(IdeaStage.CRITIC.value, "critique"),
        stale_stages=stale_stages,
        awaiting_stage=awaiting_stage,
        failed_stage=failed_stage,
        failed_error=failed_error,
        clarification_round=clarification_round,
        still_incomplete=still_incomplete,
    )


# ── GET /ideas/{idea_id}/approvals ────────────────────────────

@router.get(
    "/{idea_id}/approvals",
    response_model=ApprovalHistoryResponse,
    summary="Human approval history for an idea",
)
async def get_idea_approvals(
    idea_id: uuid.UUID,
    current_user: CurrentUser,
) -> ApprovalHistoryResponse:
    """
    يعيد كل قرارات HITL مرتبة زمنياً.
    RLS: owner يرى موافقات أفكاره؛ reviewer/admin يرون الكل.
    """
    rls_ctx = get_rls_context(current_user)

    async with get_db_session(rls_ctx) as db:
        idea = (await db.execute(
            select(Idea).where(Idea.id == idea_id)
        )).scalar_one_or_none()
        if idea is None:
            raise HTTPException(status_code=404, detail="Idea not found")

        rows = (await db.execute(
            select(Approval, StageRun, User)
            .join(StageRun, StageRun.id == Approval.stage_run_id)
            .outerjoin(User, User.id == Approval.decided_by)
            .where(Approval.idea_id == idea_id)
            .order_by(Approval.decided_at.asc())
        )).all()

    items = [
        ApprovalHistoryItem(
            id=approval.id,
            stage=stage_run.stage,
            run_number=stage_run.run_number,
            decision=approval.decision,
            comment=approval.comment,
            edit_payload=approval.edit_payload,
            decided_by_email=user.email if user else None,
            decided_by_name=user.full_name if user else None,
            decided_at=approval.decided_at,
        )
        for approval, stage_run, user in rows
    ]

    return ApprovalHistoryResponse(idea_id=idea_id, approvals=items)
