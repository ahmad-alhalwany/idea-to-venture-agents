"""
Business Case Agent — LangGraph Graph
=======================================

نفس البنية: START → [build_case] → [human_approval] → [finalize] → END

الفرق: يستقبل evaluation + market_analysis من الوكيلين السابقين.
"""

import uuid

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app.agents.state import BusinessCaseOutput, BusinessCaseState
from app.db.session import RLSContext
from app.llm.langfuse_client import create_span, create_trace, log_generation
from app.llm.prompts import BUSINESS_CASE_SYSTEM, build_business_case_prompt
from app.llm.wrapper import LLMAllProvidersFailed, call_llm_mock, call_llm_structured
from app.rag.retrieval import retrieve_for_idea


class BusinessCaseResult(BaseModel):
    estimated_cost_eur:    str       = Field(..., description="Initial cost range in EUR")
    estimated_revenue_yr1: str       = Field(..., description="Year-1 revenue range in EUR")
    break_even_months:     int       = Field(..., ge=1, le=120, description="Months to break even")
    key_assumptions:       list[str] = Field(..., description="3-5 key assumptions")
    risk_factors:          list[str] = Field(..., description="3-5 material risks")
    viability_score:       int       = Field(..., ge=1, le=10, description="Viability score 1-10")
    recommendation:        str       = Field(..., pattern="^(go|hold|no_go)$",
                                             description="go, hold, or no_go")


async def build_case_node(state: BusinessCaseState) -> dict:
    evaluation = state.get("evaluation") or {}
    market     = state.get("market_analysis") or {}

    eval_summary = evaluation.get("summary", "No prior evaluation")
    eval_score   = evaluation.get("score", 0)
    market_size  = market.get("market_size", "Unknown")
    opp_score    = market.get("opportunity_score", 0)
    market_reco  = market.get("recommendation", "unknown")
    insights     = market.get("key_insights", [])

    trace_ctx = create_trace(
        name="business_case",
        idea_id=state["idea_id"],
        user_id=state["owner_id"],
        stage_run_id=state["stage_run_id"],
        metadata={
            "title":        state["title"][:100],
            "eval_score":   eval_score,
            "opp_score":    opp_score,
        },
    )
    span = create_span(
        trace_ctx=trace_ctx,
        name="build_case_node",
        metadata={"title": state["title"][:100]},
    )
    span_id = span.id if span else None

    viewer_id = state.get("viewer_id") or state["owner_id"]
    viewer_role = state.get("viewer_role") or "reviewer"
    rls_ctx = RLSContext(
        user_id=uuid.UUID(str(viewer_id)),
        user_role=str(viewer_role),
    )
    _, kb_hits, _ = await retrieve_for_idea(
        rls_ctx=rls_ctx,
        title=state["title"],
        description=state["description"],
        idea_id=uuid.UUID(str(state["idea_id"])),
    )
    kb_payload = [
        {
            "source": h.source,
            "chunk_index": h.chunk_index,
            "content": h.content,
            "similarity": h.similarity,
        }
        for h in kb_hits
    ]

    user_prompt = build_business_case_prompt(
        title=state["title"],
        description=state["description"],
        evaluation_summary=eval_summary,
        evaluation_score=eval_score,
        market_size=market_size,
        opportunity_score=opp_score,
        market_recommendation=market_reco,
        key_insights=insights,
        reviewer_feedback=state.get("reviewer_feedback"),
        kb_excerpts=kb_payload,
    )

    try:
        result, log = await call_llm_structured(
            system_prompt=BUSINESS_CASE_SYSTEM,
            user_prompt=user_prompt,
            output_schema=BusinessCaseResult,
            timeout_secs=45,
        )
    except LLMAllProvidersFailed as exc:
        print(f"⚠️  Business Case agent: all providers failed, using mock. Errors: {exc.errors}")
        result, log = await call_llm_mock(
            output_schema=BusinessCaseResult,
            title=state["title"],
        )

    data = result.model_dump()
    business_case: BusinessCaseOutput = {
        "estimated_cost_eur":    data["estimated_cost_eur"],
        "estimated_revenue_yr1": data["estimated_revenue_yr1"],
        "break_even_months":     data["break_even_months"],
        "key_assumptions":       data["key_assumptions"],
        "risk_factors":          data["risk_factors"],
        "viability_score":       data["viability_score"],
        "recommendation":        data["recommendation"],
    }

    if trace_ctx:
        log_generation(
            trace_ctx=trace_ctx,
            span_id=span_id,
            name="llm_business_case",
            model=log.model,
            provider=log.provider,
            prompt_input=f"SYSTEM:\n{BUSINESS_CASE_SYSTEM}\n\nUSER:\n{user_prompt}",
            output=str(business_case),
            tokens_in=log.tokens_in,
            tokens_out=log.tokens_out,
            cost_eur=log.cost_eur,
            latency_ms=log.latency_ms,
            is_mock=(log.provider == "mock"),
        )
        if span:
            span.end()

    print(
        f"💼 Business Case [{log.provider}/{log.model}] "
        f"'{state['title'][:40]}' → viability={business_case['viability_score']} "
        f"({log.latency_ms}ms)"
    )

    return {
        "business_case":     business_case,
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


def human_approval_node(state: BusinessCaseState) -> dict:
    decision = interrupt({
        "prompt":         "Please review the business case and decide:",
        "business_case":  state["business_case"],
        "idea_title":     state["title"],
    })
    return {
        "human_decision": decision.get("decision"),
        "human_comment":  decision.get("comment", ""),
    }


def finalize_node(state: BusinessCaseState) -> dict:
    decision = state.get("human_decision", "unknown")
    print(f"✅ Business case decision for '{state['title'][:40]}': {decision}")
    return {}


def build_business_case_graph(checkpointer):
    builder = StateGraph(BusinessCaseState)
    builder.add_node("build_case",     build_case_node)
    builder.add_node("human_approval", human_approval_node)
    builder.add_node("finalize",       finalize_node)
    builder.add_edge(START,            "build_case")
    builder.add_edge("build_case",     "human_approval")
    builder.add_edge("human_approval", "finalize")
    builder.add_edge("finalize",       END)
    return builder.compile(checkpointer=checkpointer)
