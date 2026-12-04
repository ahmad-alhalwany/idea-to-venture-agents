"""
Intake Agent — LangGraph Graph
================================

يفحص اكتمال الفكرة قبل Evaluator.
START → [check_intake] → [human_approval] → [finalize] → END
"""

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app.agents.clarifications import apply_still_incomplete, drop_answered_questions, should_escalate
from app.agents.idea_context import build_idea_context
from app.agents.state import IntakeOutput, IntakeState
from app.llm.langfuse_client import create_span, create_trace, log_generation
from app.llm.prompts import INTAKE_SYSTEM, build_intake_prompt
from app.llm.wrapper import call_llm_structured


class IntakeResult(BaseModel):
    is_complete:          bool
    clarifying_questions: list[str] = Field(default_factory=list)
    missing_aspects:      list[str] = Field(default_factory=list)
    readiness_notes:      str
    recommendation:       str = Field(..., pattern="^(ready|needs_clarification)$")


async def check_intake_node(state: IntakeState) -> dict:
    trace_ctx = create_trace(
        name="intake",
        idea_id=state["idea_id"],
        user_id=state["owner_id"],
        stage_run_id=state["stage_run_id"],
        metadata={"title": state["title"][:100]},
    )
    span = create_span(
        trace_ctx=trace_ctx,
        name="check_intake_node",
        metadata={"title": state["title"][:100]},
    )
    span_id = span.id if span else None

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
        + build_intake_prompt(
            state["title"],
            state["description"],
            reviewer_feedback=None,
            owner_answers=None,  # already in shared context
        )
    )

    result, log = await call_llm_structured(
        system_prompt=INTAKE_SYSTEM,
        user_prompt=user_prompt,
        output_schema=IntakeResult,
        timeout_secs=45,
        mock_title=state["title"],
    )

    data = result.model_dump()
    questions = drop_answered_questions(data["clarifying_questions"], state.get("owner_answers"))
    if len(questions) < len(data["clarifying_questions"]):
        print(f"⚠️  Intake: dropped {len(data['clarifying_questions']) - len(questions)} question(s) the owner already answered")
    intake_result: IntakeOutput = {
        "is_complete":          data["is_complete"],
        "clarifying_questions": questions,
        "missing_aspects":      data["missing_aspects"],
        "readiness_notes":      data["readiness_notes"],
        "recommendation":       data["recommendation"],
        "still_incomplete":     False,
    }

    # بعد جولتين أجوبة من الـ owner وما زالت ناقصة → escalate للـ reviewer
    round_n = int(state.get("clarification_round") or 0)
    # ... or every question was already answered: nothing left for the owner, so the reviewer decides
    all_answered = (
        intake_result["recommendation"] == "needs_clarification"
        and not questions
        and bool(data["clarifying_questions"])
    )
    if should_escalate(intake_result["recommendation"], round_n) or all_answered:
        intake_result = apply_still_incomplete(intake_result)  # type: ignore[assignment]

    if trace_ctx:
        log_generation(
            trace_ctx=trace_ctx,
            span_id=span_id,
            name="llm_intake",
            model=log.model,
            provider=log.provider,
            prompt_input=f"SYSTEM:\n{INTAKE_SYSTEM}\n\nUSER:\n{user_prompt}",
            output=str(intake_result),
            tokens_in=log.tokens_in,
            tokens_out=log.tokens_out,
            cost_eur=log.cost_eur,
            latency_ms=log.latency_ms,
            is_mock=(log.provider == "mock"),
        )
        if span:
            span.end()

    print(
        f"📥 Intake [{log.provider}/{log.model}] "
        f"'{state['title'][:40]}' → {intake_result['recommendation']} "
        f"({log.latency_ms}ms)"
    )

    return {
        "intake_result": intake_result,
        "llm_call_log": {
            "stage_run_id":  state["stage_run_id"],
            "provider":      log.provider,
            "model":         log.model,
            "tokens_in":     log.tokens_in,
            "tokens_out":    log.tokens_out,
            "cost_eur":      log.cost_eur,
            "latency_ms":    log.latency_ms,
            "status":        log.status,
            "error_message": log.error_message,
        },
        "langfuse_trace_id": trace_ctx.trace_id if trace_ctx else None,
    }


def human_approval_node(state: IntakeState) -> dict:
    decision = interrupt({
        "prompt":        "Review intake check and decide:",
        "intake_result": state["intake_result"],
        "idea_title":    state["title"],
    })
    return {
        "human_decision": decision.get("decision"),
        "human_comment":  decision.get("comment", ""),
    }


def finalize_node(state: IntakeState) -> dict:
    decision = state.get("human_decision", "unknown")
    print(f"✅ Intake decision for '{state['title'][:40]}': {decision}")
    return {}


def build_intake_graph(checkpointer):
    builder = StateGraph(IntakeState)
    builder.add_node("check_intake",    check_intake_node)
    builder.add_node("human_approval", human_approval_node)
    builder.add_node("finalize",       finalize_node)
    builder.add_edge(START,            "check_intake")
    builder.add_edge("check_intake",    "human_approval")
    builder.add_edge("human_approval", "finalize")
    builder.add_edge("finalize",       END)
    return builder.compile(checkpointer=checkpointer)
