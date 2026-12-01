"""
Business Case Agent — LangGraph Graph
=======================================

START → [build_case] → [human_approval] → [finalize] → END

LLM proposes assumptions only; Python compute_finance owns totals / break-even.
"""

import uuid

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app.agents.finance import (
    CostLine,
    compute_finance,
    validate_price_against_owner,
    verify_owner_sources,
)
from app.agents.idea_context import build_idea_context, extract_eur_amounts, extract_owner_price_eur
from app.agents.state import BusinessCaseOutput, BusinessCaseState
from app.db.session import RLSContext
from app.llm.langfuse_client import create_span, create_trace, log_generation
from app.llm.prompts import BUSINESS_CASE_SYSTEM, build_business_case_prompt
from app.llm.wrapper import call_llm_structured
from app.rag.retrieval import retrieve_for_idea


class CostItemSchema(BaseModel):
    name: str = Field(..., description="Cost line name")
    amount_eur: float = Field(..., ge=0, description="Amount in EUR")
    source: str = Field(..., pattern="^(owner|market|assumption)$")
    cost_type: str = Field(
        ...,
        pattern="^(one_time|monthly)$",
        description="one_time | monthly",
    )


class BusinessCaseResult(BaseModel):
    """LLM output = assumptions only. Totals are computed in Python."""

    price_per_month: float = Field(..., gt=0)
    price_source: str = Field(..., pattern="^(owner|market|assumption)$")
    customers_by_month: list[int] = Field(..., min_length=1, max_length=36)
    cost_items: list[CostItemSchema] = Field(..., min_length=1)
    risk_factors: list[str] = Field(...)
    viability_score: int = Field(..., ge=1, le=10)
    recommendation: str = Field(..., pattern="^(go|hold|no_go)$")


async def build_case_node(state: BusinessCaseState) -> dict:
    evaluation = state.get("evaluation") or {}
    market = state.get("market_analysis") or {}

    owner_answers = state.get("owner_answers")
    owner_price = state.get("owner_stated_price_eur")
    if owner_price is None:
        owner_price = extract_owner_price_eur(owner_answers)

    trace_ctx = create_trace(
        name="business_case",
        idea_id=state["idea_id"],
        user_id=state["owner_id"],
        stage_run_id=state["stage_run_id"],
        metadata={"title": state["title"][:100]},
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

    shared = build_idea_context(
        title=state["title"],
        description=state["description"],
        owner_answers=owner_answers,
        owner_stated_price_eur=owner_price,
        evaluation=evaluation if evaluation else None,
        market_analysis=market if market else None,
        reviewer_feedback=state.get("reviewer_feedback"),
    )
    user_prompt = build_business_case_prompt(
        shared_context=shared,
        evaluation_summary=evaluation.get("summary", "No prior evaluation"),
        evaluation_score=evaluation.get("score", 0),
        market_size=market.get("market_size", "Unknown"),
        opportunity_score=market.get("opportunity_score", 0),
        market_recommendation=market.get("recommendation", "unknown"),
        key_insights=market.get("key_insights", []),
        kb_excerpts=kb_payload,
        owner_stated_price_eur=owner_price,
    )

    result, log = await call_llm_structured(
        system_prompt=BUSINESS_CASE_SYSTEM,
        user_prompt=user_prompt,
        output_schema=BusinessCaseResult,
        timeout_secs=45,
        mock_title=state["title"],
        max_tokens=2048,
    )

    price_conflict = validate_price_against_owner(
        price_per_month=result.price_per_month,
        owner_stated_price_eur=owner_price,
    )

    price_source, cost_lines, source_downgrades = verify_owner_sources(
        price_per_month=result.price_per_month,
        price_source=result.price_source,
        cost_items=[
            CostLine(
                name=c.name,
                amount_eur=c.amount_eur,
                source=c.source,
                cost_type=c.cost_type,
            )
            for c in result.cost_items
        ],
        owner_amounts=extract_eur_amounts(owner_answers),
    )

    finance = compute_finance(
        price_per_month=result.price_per_month,
        price_source=price_source,
        customers_by_month=result.customers_by_month,
        cost_items=cost_lines,
    )

    business_case: BusinessCaseOutput = {
        "estimated_cost_eur": finance.estimated_cost_eur,
        "estimated_revenue_yr1": finance.estimated_revenue_yr1,
        "break_even_months": finance.break_even_months,
        "break_even_label": finance.break_even_label,
        "key_assumptions": finance.key_assumptions,
        "risk_factors": result.risk_factors,
        "viability_score": result.viability_score,
        "recommendation": result.recommendation,
        "price_per_month": result.price_per_month,
        "price_source": price_source,
        "customers_by_month": list(result.customers_by_month),
        "cost_items": [
            {
                "name": c.name,
                "amount_eur": c.amount_eur,
                "source": c.source,
                "cost_type": c.cost_type,
            }
            for c in cost_lines
        ],
        "source_downgrades": source_downgrades,
        "computed_by": "python",
        "finance": finance.as_dict(),
        "price_conflict": price_conflict,
        "owner_stated_price_eur": owner_price,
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

    conflict_flag = " CONFLICT" if price_conflict else ""
    print(
        f"💼 Business Case [{log.provider}/{log.model}] "
        f"'{state['title'][:40]}' → viability={business_case['viability_score']} "
        f"BE={finance.break_even_label}{conflict_flag} ({log.latency_ms}ms)"
    )

    return {
        "business_case": business_case,
        "llm_call_log": {
            "stage_run_id": state["stage_run_id"],
            "provider": log.provider,
            "model": log.model,
            "tokens_in": log.tokens_in,
            "tokens_out": log.tokens_out,
            "cost_eur": log.cost_eur,
            "latency_ms": log.latency_ms,
            "status": log.status,
            "error_message": log.error_message,
            "finish_reason": log.finish_reason,
        },
        "langfuse_trace_id": trace_ctx.trace_id if trace_ctx else None,
    }


def human_approval_node(state: BusinessCaseState) -> dict:
    decision = interrupt({
        "prompt": "Please review the business case and decide:",
        "business_case": state["business_case"],
        "idea_title": state["title"],
    })
    return {
        "human_decision": decision.get("decision"),
        "human_comment": decision.get("comment", ""),
    }


def finalize_node(state: BusinessCaseState) -> dict:
    decision = state.get("human_decision", "unknown")
    print(f"✅ Business case decision for '{state['title'][:40]}': {decision}")
    return {}


def build_business_case_graph(checkpointer):
    builder = StateGraph(BusinessCaseState)
    builder.add_node("build_case", build_case_node)
    builder.add_node("human_approval", human_approval_node)
    builder.add_node("finalize", finalize_node)
    builder.add_edge(START, "build_case")
    builder.add_edge("build_case", "human_approval")
    builder.add_edge("human_approval", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=checkpointer)
