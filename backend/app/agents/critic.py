"""
Critic Agent — LangGraph Graph
================================

Adversarial reviewer على مخرجات Evaluator + Market + Business Case.
START → [critique] → [human_approval] → [finalize] → END
"""

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.agents.idea_context import build_idea_context
from app.agents.state import CriticOutput, CriticState
from app.llm.langfuse_client import create_span, create_trace, log_generation
from app.llm.prompts import CRITIC_SYSTEM, build_critic_prompt
from app.llm.wrapper import call_llm_structured


class SourceRef(BaseModel):
    agent: Literal["owner", "evaluation", "market_analysis", "business_case"]
    field: str = Field(..., min_length=1, description="Field name in that agent's output, e.g. 'recommendation' or 'feasibility.score'")


class Contradiction(BaseModel):
    issue: str = Field(..., min_length=1)
    a: SourceRef
    b: SourceRef

    @model_validator(mode="after")
    def _two_different_sources(self) -> "Contradiction":
        if (self.a.agent, self.a.field) == (self.b.agent, self.b.field):
            raise ValueError("a contradiction needs two different sources")
        return self


class CriticResult(BaseModel):
    overall_risk:           str       = Field(..., pattern="^(low|medium|high)$")
    weaknesses:             list[str] = Field(..., description="3-6 concrete weaknesses")
    contradictions:         list[Contradiction] = Field(default_factory=list)
    missing_info:           list[str] = Field(..., description="2-5 missing items")
    confidence_in_pipeline: int       = Field(..., ge=1, le=10)
    recommendation:         str       = Field(..., pattern="^(advance|revise|kill)$")


def _has_key_anywhere(output: Any, key: str) -> bool:
    if isinstance(output, dict):
        return key in output or any(_has_key_anywhere(v, key) for v in output.values())
    if isinstance(output, list):
        return any(_has_key_anywhere(v, key) for v in output)
    return False


def _has_field(output: Any, dotted: str) -> bool:
    """Exact dotted path, or the leaf key nested anywhere (LLM writes 'revenue_yr1_eur'
    for 'finance.revenue_yr1_eur'). A key that exists nowhere is still rejected."""
    node = output
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return _has_key_anywhere(output, dotted.split(".")[-1])
        node = node[part]
    return True


def grounded_contradictions(contradictions: list[dict], outputs: dict[str, Any]) -> list[dict]:
    """Keep only contradictions whose two sources exist in the agents' real outputs
    (the 'owner' side must have owner answers). Drops invented references."""
    def ok(ref: dict) -> bool:
        if ref["agent"] == "owner":
            return bool(outputs.get("owner"))
        return _has_field(outputs.get(ref["agent"]), ref["field"])
    return [c for c in contradictions if ok(c["a"]) and ok(c["b"])]


async def critique_node(state: CriticState) -> dict:
    evaluation = state.get("evaluation") or {}
    market     = state.get("market_analysis") or {}
    business   = state.get("business_case") or {}

    trace_ctx = create_trace(
        name="critic",
        idea_id=state["idea_id"],
        user_id=state["owner_id"],
        stage_run_id=state["stage_run_id"],
        metadata={"title": state["title"][:100]},
    )
    span = create_span(
        trace_ctx=trace_ctx,
        name="critique_node",
        metadata={"title": state["title"][:100]},
    )
    span_id = span.id if span else None

    shared = build_idea_context(
        title=state["title"],
        description=state["description"],
        owner_answers=state.get("owner_answers"),
        owner_stated_price_eur=state.get("owner_stated_price_eur"),
        evaluation=evaluation if evaluation else None,
        market_analysis=market if market else None,
        business_case=business if business else None,
        reviewer_feedback=state.get("reviewer_feedback"),
    )
    user_prompt = build_critic_prompt(
        shared_context=shared,
        evaluation=evaluation,
        market_analysis=market,
        business_case=business,
    )

    result, log = await call_llm_structured(
        system_prompt=CRITIC_SYSTEM,
        user_prompt=user_prompt,
        output_schema=CriticResult,
        timeout_secs=45,
        mock_title=state["title"],
    )

    data = result.model_dump()
    contradictions = grounded_contradictions(
        data["contradictions"],
        {"owner": state.get("owner_answers"), "evaluation": evaluation,
         "market_analysis": market, "business_case": business},
    )
    if len(contradictions) < len(data["contradictions"]):
        print(f"⚠️  Critic: dropped {len(data['contradictions']) - len(contradictions)} contradiction(s) citing fields that don't exist")
    critique: CriticOutput = {
        "overall_risk":           data["overall_risk"],
        "weaknesses":             data["weaknesses"],
        "contradictions":         contradictions,
        "missing_info":           data["missing_info"],
        "confidence_in_pipeline": data["confidence_in_pipeline"],
        "recommendation":         data["recommendation"],
    }

    if trace_ctx:
        log_generation(
            trace_ctx=trace_ctx,
            span_id=span_id,
            name="llm_critic",
            model=log.model,
            provider=log.provider,
            prompt_input=f"SYSTEM:\n{CRITIC_SYSTEM}\n\nUSER:\n{user_prompt}",
            output=str(critique),
            tokens_in=log.tokens_in,
            tokens_out=log.tokens_out,
            cost_eur=log.cost_eur,
            latency_ms=log.latency_ms,
            is_mock=(log.provider == "mock"),
        )
        if span:
            span.end()

    print(
        f"🔎 Critic [{log.provider}/{log.model}] "
        f"'{state['title'][:40]}' → confidence={critique['confidence_in_pipeline']} "
        f"risk={critique['overall_risk']} ({log.latency_ms}ms)"
    )

    return {
        "critique": critique,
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


def human_approval_node(state: CriticState) -> dict:
    decision = interrupt({
        "prompt":     "Please review the critic report and decide:",
        "critique":   state["critique"],
        "idea_title": state["title"],
    })
    return {
        "human_decision": decision.get("decision"),
        "human_comment":  decision.get("comment", ""),
    }


def finalize_node(state: CriticState) -> dict:
    decision = state.get("human_decision", "unknown")
    print(f"✅ Critic decision for '{state['title'][:40]}': {decision}")
    return {}


def build_critic_graph(checkpointer):
    builder = StateGraph(CriticState)
    builder.add_node("critique",       critique_node)
    builder.add_node("human_approval", human_approval_node)
    builder.add_node("finalize",       finalize_node)
    builder.add_edge(START,            "critique")
    builder.add_edge("critique",       "human_approval")
    builder.add_edge("human_approval", "finalize")
    builder.add_edge("finalize",       END)
    return builder.compile(checkpointer=checkpointer)
