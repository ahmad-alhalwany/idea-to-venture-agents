"""
Evaluator Agent — LangGraph Graph
===================================

البنية:
    START → [evaluate_idea] → [human_approval] → [finalize] → END

    evaluate_idea:   يستدعي LLM ويُنتج تقييماً منظَّماً
    human_approval:  يستدعي interrupt() ويتوقف — ينتظر موافقة بشرية
    finalize:        يُسجِّل القرار ويُحدِّث state

الـ interrupt():
    عند استدعائه، LangGraph يرفع exception داخلية تلتقطها
    آلية الـ checkpointer وتحفظ الـ state كاملاً في PostgreSQL.
    عند استئناف التنفيذ (resume)، يعود التنفيذ لنفس النقطة
    في الـ node مع القيمة التي مررناها.

التغيير الرئيسي من MemorySaver:
    build_evaluator_graph() الآن يستقبل checkpointer كـ parameter
    بدلاً من إنشائه داخلياً. هذا يسمح لـ main.py بتمرير
    AsyncPostgresSaver المُهيَّأ مع connection pool.
"""

import uuid

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app.agents.state import EvaluationOutput, EvaluatorState
from app.db.session import RLSContext
from app.llm.langfuse_client import create_span, create_trace, log_generation
from app.agents.idea_context import build_idea_context
from app.llm.prompts import EVALUATOR_SYSTEM, build_evaluator_prompt
from app.llm.wrapper import call_llm_structured
from app.rag.retrieval import retrieve_for_idea


# ── Pydantic Schema for Structured Output ────────────────────

class CriterionScore(BaseModel):
    """Score + reason for one evaluation_criteria.md dimension."""
    score:  int = Field(..., ge=1, le=10, description="Criterion score 1-10")
    reason: str = Field(..., description="Short justification grounded in the idea text")


class EvaluationResult(BaseModel):
    """
    نستخدم Pydantic هنا (وليس TypedDict) لأن:
    - LangChain with_structured_output() يحتاج Pydantic
    - Field() يضيف descriptions تساعد الـ LLM على الفهم
    - Validation تلقائية (score بين 1-10)
    """
    score:          int         = Field(..., ge=1, le=10, description="Overall score 1-10")
    summary:        str         = Field(..., description="2-3 sentence evaluation summary")
    strengths:      list[str]   = Field(..., description="List of key strengths")
    weaknesses:     list[str]   = Field(..., description="List of key weaknesses")
    recommendation: str         = Field(..., pattern="^(proceed|reject)$",
                                        description="Either 'proceed' or 'reject'")
    feasibility:    CriterionScore = Field(..., description="Feasibility / 90-day pilot path")
    innovation:     CriterionScore = Field(..., description="Innovation vs existing solutions")
    risk:           CriterionScore = Field(..., description="Risk & compliance (GDPR, works-council)")
    strategic_fit:  CriterionScore = Field(..., description="Strategic fit with core business")


# ── Node 1: Evaluate Idea (Real LLM + Fallback) ───────────────

async def evaluate_idea_node(state: EvaluatorState) -> dict:
    """
    يُقيِّم الفكرة باستخدام LLM Wrapper:
    1. يجرّب Groq (إذا كان API key متاحاً)
    2. ثم Gemini (إذا كان API key متاحاً)
    3. ثم Ollama (إذا كان شغّالاً محلياً)
    4. وإذا فشل الكل → Mock (للـ development فقط)

    الـ Langfuse tracing:
        - ننشئ trace جديد إذا لم يكن موجوداً (أول node في الـ graph)
        - ننشئ span لـ node هذا
        - نُسجّل الـ LLM generation بكل بياناتها
    """
    # 1. إنشاء Langfuse trace (أو استخدام موجود)
    trace_ctx = create_trace(
        name="evaluate_idea",
        idea_id=state["idea_id"],
        user_id=state["owner_id"],
        stage_run_id=state["stage_run_id"],
        metadata={"title": state["title"][:100]},
    )

    # 2. فتح span للـ node هذا
    span = create_span(
        trace_ctx=trace_ctx,
        name="evaluate_idea_node",
        metadata={"title": state["title"][:100]},
    )
    span_id = span.id if span else None

    # 2b. RAG — similar ideas + KB (RLS عبر viewer)
    viewer_id = state.get("viewer_id") or state["owner_id"]
    viewer_role = state.get("viewer_role") or "reviewer"
    rls_ctx = RLSContext(
        user_id=uuid.UUID(str(viewer_id)),
        user_role=str(viewer_role),
    )
    similar, kb_hits, _ = await retrieve_for_idea(
        rls_ctx=rls_ctx,
        title=state["title"],
        description=state["description"],
        idea_id=uuid.UUID(str(state["idea_id"])),
    )
    similar_payload = [
        {"id": str(s.id), "title": s.title, "similarity": s.similarity}
        for s in similar
    ]
    kb_payload = [
        {
            "source": h.source,
            "chunk_index": h.chunk_index,
            "content": h.content,
            "similarity": h.similarity,
        }
        for h in kb_hits
    ]

    # 3. بناء الـ prompts لنُسجّلها في Langfuse
    shared = build_idea_context(
        title=state["title"],
        description=state["description"],
        owner_answers=state.get("owner_answers"),
        owner_stated_price_eur=state.get("owner_stated_price_eur"),
        reviewer_feedback=state.get("reviewer_feedback"),
    )
    user_prompt = (
        shared
        + "\n\n"
        + build_evaluator_prompt(
            state["title"],
            state["description"],
            reviewer_feedback=None,  # already in shared context
            similar_ideas=similar_payload,
            kb_excerpts=kb_payload,
        )
    )
    result, log = await call_llm_structured(
        system_prompt=EVALUATOR_SYSTEM,
        user_prompt=user_prompt,
        output_schema=EvaluationResult,
        timeout_secs=45,
        mock_title=state["title"],
    )

    evaluation: EvaluationOutput = {
        **result.model_dump(),
        "similar_idea_ids": [s["id"] for s in similar_payload],
        "similar_ideas": [
            {"id": s["id"], "title": s["title"]} for s in similar_payload
        ],
        "kb_sources": [f"{k['source']}#{k['chunk_index']}" for k in kb_payload],
    }

    # 4. تسجيل الـ LLM generation في Langfuse
    if trace_ctx:
        log_generation(
            trace_ctx=trace_ctx,
            span_id=span_id,
            name="llm_evaluation",
            model=log.model,
            provider=log.provider,
            prompt_input=f"SYSTEM:\n{EVALUATOR_SYSTEM}\n\nUSER:\n{user_prompt}",
            output=str(evaluation),
            tokens_in=log.tokens_in,
            tokens_out=log.tokens_out,
            cost_eur=log.cost_eur,
            latency_ms=log.latency_ms,
            is_mock=(log.provider == "mock"),
        )
        # نُغلق الـ span
        if span:
            span.end()

    print(
        f"🤖 Evaluator [{log.provider}/{log.model}] "
        f"'{state['title'][:40]}' → score={evaluation['score']} "
        f"({log.latency_ms}ms)"
    )

    # نحفظ الـ log كـ dict في الـ state
    # الـ router سيقرأه بعد ainvoke() ويحفظه في llm_calls table
    llm_call_log = {
        "stage_run_id":  state["stage_run_id"],
        "provider":      log.provider,
        "model":         log.model,
        "tokens_in":     log.tokens_in,
        "tokens_out":    log.tokens_out,
        "cost_eur":      log.cost_eur,
        "latency_ms":    log.latency_ms,
        "status":        log.status,
        "error_message": log.error_message,
    }

    return {
        "evaluation":        evaluation,
        "llm_call_log":      llm_call_log,
        "langfuse_trace_id": trace_ctx.trace_id if trace_ctx else None,
    }


# ── Node 2: Human Approval Gate ──────────────────────────────

def human_approval_node(state: EvaluatorState) -> dict:
    """
    هذا هو قلب Priority #1: Human approval before every stage transition.

    interrupt() يُوقف الـ graph هنا:
    - يحفظ الـ state كاملاً في PostgreSQL (via AsyncPostgresSaver)
    - يُعيد التحكم للـ caller (FastAPI endpoint)
    - ينتظر حتى يُستأنف بـ Command(resume=value)

    عند الاستئناف:
        decision = ما أرسله الـ reviewer عبر POST /ideas/{id}/decide
        {"decision": "approved", "comment": "..."}
    """
    decision = interrupt({
        "prompt": "Please review the AI evaluation and decide:",
        "evaluation": state["evaluation"],
        "idea_title": state["title"],
    })

    return {
        "human_decision": decision.get("decision"),
        "human_comment":  decision.get("comment", ""),
    }


# ── Node 3: Finalize ─────────────────────────────────────────

def finalize_node(state: EvaluatorState) -> dict:
    """
    يُسجِّل القرار النهائي.
    هنا لاحقاً: تحديث الـ DB (approval record، audit log).
    """
    decision = state.get("human_decision", "unknown")
    print(f"✅ Evaluation decision for '{state['title'][:40]}': {decision}")
    return {}


# ── Build Graph ───────────────────────────────────────────────

def build_evaluator_graph(checkpointer):
    """
    يبني ويُجمِّع الـ graph مع checkpointer مُمرَّر من الخارج.

    لماذا نمرر الـ checkpointer بدلاً من إنشائه هنا؟
        AsyncPostgresSaver يحتاج connection pool يُنشأ في الـ lifespan.
        لا يمكن إنشاؤه قبل startup.
        هذا النمط يُسمّى Dependency Injection — نفس مبدأ FastAPI Depends.

    يُستدعى مرة واحدة في main.py lifespan ويُخزَّن في app.state.
    """
    builder = StateGraph(EvaluatorState)

    builder.add_node("evaluate",       evaluate_idea_node)
    builder.add_node("human_approval", human_approval_node)
    builder.add_node("finalize",       finalize_node)

    builder.add_edge(START,            "evaluate")
    builder.add_edge("evaluate",       "human_approval")
    builder.add_edge("human_approval", "finalize")
    builder.add_edge("finalize",       END)

    return builder.compile(checkpointer=checkpointer)
