"""
Market Analysis Agent — LangGraph Graph
==========================================

نفس بنية الـ Evaluator Agent بالضبط:
    START → [analyze_market] → [human_approval] → [finalize] → END

الفرق الجوهري:
    1. يستقبل `evaluation` من الـ state (نتيجة الـ Evaluator Agent)
    2. يُنتج `market_analysis` بدلاً من `evaluation`

هذا يثبت للمقابلة أن الـ pattern قابل للتكرار:
    - نفس LangGraph structure
    - نفس interrupt() للموافقة البشرية
    - نفس PostgresSaver للـ checkpointing
    - context يتراكم بين الـ agents
"""

import uuid

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from app.agents.state import MarketAnalysisState, MarketOutput
from app.llm.langfuse_client import create_span, create_trace, log_generation
from app.llm.prompts import (
    MARKET_ANALYST_SYSTEM,
    MARKET_SEARCH_QUERIES_SYSTEM,
    build_market_prompt,
    build_market_search_queries_prompt,
)
from app.agents.idea_context import build_idea_context
from app.agents.market_citations import ensure_insights_grounded
from app.llm.wrapper import call_llm_structured, configured_provider_chain
from app.guardrail.client import filter_safe_snippets
from app.tools.web_search import SearchHit, format_hits_for_prompt, search_web


def is_low_evidence(screened: int, kept: int) -> bool:
    """True when more than half of the screened snippets were dropped, including none left."""
    if screened <= 0:
        return False
    return kept * 2 < screened


# ── Pydantic Schema for Structured Output ────────────────────

class CompetitorSchema(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(..., description="Competitor or product-category name")
    description: str = Field(
        default="",
        description="One short sentence on position",
    )
    threat: str = Field(
        default="medium",
        description="low | medium | high",
    )


class MarketSearchQueries(BaseModel):
    """2-3 research queries — not the idea title as a product name."""
    queries: list[str] = Field(..., min_length=1, max_length=3)


class MarketAnalysisResult(BaseModel):
    """
    Keep fields simple — Groq gpt-oss often renames keys or truncates long JSON.
    Accept common aliases for market_size; mark estimates as assumptions.
    """
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    market_size: str = Field(
        ...,
        validation_alias=AliasChoices(
            "market_size",
            "market_size_estimate",
            "marketSize",
            "size_estimate",
        ),
        description="SHORT text estimate, e.g. '~€500M Europe'",
    )
    market_size_is_assumption: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "market_size_is_assumption",
            "is_assumption",
            "market_size_assumption",
        ),
        description="True when the size is inferred / not from a hard source",
    )
    top_competitors: list[CompetitorSchema] = Field(
        default_factory=list,
        description="0-4 competitors (name + short description)",
    )
    opportunity_score: int = Field(..., ge=1, le=10, description="1-10")
    key_insights: list[str] = Field(
        default_factory=list,
        description=(
            "2-4 short insights; EACH must cite [n] from research OR start with "
            "'assumption:'"
        ),
    )
    recommendation: str = Field(
        ...,
        pattern="^(invest|monitor|avoid)$",
        description="invest | monitor | avoid",
    )


# ── Node 1: Analyze Market ────────────────────────────────────

async def analyze_market_node(state: MarketAnalysisState) -> dict:
    """
    يُحلِّل السوق باستخدام LLM Wrapper.

    الفرق عن evaluate_idea_node:
        يقرأ state["evaluation"] ويُمرِّره للـ LLM كـ context.
        هذا هو جوهر multi-agent context passing.
    """
    # استخراج نتيجة الـ Evaluator (إذا وُجدت)
    evaluation = state.get("evaluation") or {}
    eval_summary = evaluation.get("summary", "No prior evaluation available")
    eval_score   = evaluation.get("score", 0)
    strengths    = evaluation.get("strengths", [])

    # 1. Langfuse trace
    trace_ctx = create_trace(
        name="market_analysis",
        idea_id=state["idea_id"],
        user_id=state["owner_id"],
        stage_run_id=state["stage_run_id"],
        metadata={
            "title":          state["title"][:100],
            "eval_score":     eval_score,
        },
    )
    span = create_span(
        trace_ctx=trace_ctx,
        name="analyze_market_node",
        metadata={"title": state["title"][:100]},
    )
    span_id = span.id if span else None

    shared = build_idea_context(
        title=state["title"],
        description=state["description"],
        owner_answers=state.get("owner_answers"),
        owner_stated_price_eur=state.get("owner_stated_price_eur"),
        evaluation=evaluation if evaluation else None,
        reviewer_feedback=state.get("reviewer_feedback"),
    )

    # 2. LLM يولّد 2-3 search queries (مش عنوان الفكرة كـ brand)
    queries_prompt = (
        shared
        + "\n\n"
        + build_market_search_queries_prompt(
            title=state["title"],
            description=state["description"],
            reviewer_feedback=None,
            evaluation_summary=eval_summary,
        )
    )
    queries_out, q_log = await call_llm_structured(
        system_prompt=MARKET_SEARCH_QUERIES_SYSTEM,
        user_prompt=queries_prompt,
        output_schema=MarketSearchQueries,
        timeout_secs=30,
        mock_title=state["title"],
        max_tokens=512,
    )
    search_queries = [q.strip() for q in queries_out.queries if q and q.strip()][:3]
    if not search_queries:
        search_queries = [f"{state['description'][:80]} market competitors Europe"]

    # 3. Live web research لكل query — فلترة إعلانات + نتائج غير ذات صلة
    search_context = f"{state['title']} {state['description']}"
    hits: list[SearchHit] = []
    seen_urls: set[str] = set()
    for q in search_queries:
        for h in await search_web(q, max_results=4, context=search_context):
            if h.url in seen_urls:
                continue
            seen_urls.add(h.url)
            hits.append(h)
        if len(hits) >= 8:
            break

    # Indirect prompt-injection screen (eu-guardrail-slm / research protocol):
    # drop poisoned web snippets before they enter the LLM context.
    safe_pairs = await filter_safe_snippets(
        [(h.url, h.snippet or "") for h in hits],
        checkpoint="web_snippet",
        idea_id=uuid.UUID(str(state["idea_id"])) if state.get("idea_id") else None,
        stage_run_id=uuid.UUID(str(state["stage_run_id"])) if state.get("stage_run_id") else None,
    )
    safe_urls = {url for url, _ in safe_pairs}
    screened = len(hits)
    kept = len(safe_urls)
    low_evidence = is_low_evidence(screened, kept)
    if kept < screened:
        dropped = screened - kept
        print(f"🛡️ Guardrail dropped {dropped} web snippet(s) (indirect injection)")
        hits = [h for h in hits if h.url in safe_urls]
    if low_evidence:
        print(f"⚠️  Market low evidence: kept {kept}/{screened} web snippet(s)")

    # Local models (Ollama) choke on long research blocks — keep snippets short
    # IMPORTANT: sources list MUST match what the LLM saw (citation index alignment)
    compact = "ollama" in configured_provider_chain()
    prompt_cap = 4 if compact else 8
    prompt_hits = hits[:prompt_cap]
    research_block = format_hits_for_prompt(
        prompt_hits,
        max_hits=prompt_cap,
        max_snippet=120 if compact else 280,
    )
    print(
        f"🔎 Market web search: {len(prompt_hits)} hit(s) shown "
        f"(raw kept {len(hits)}) from {len(search_queries)} quer(y/ies)"
        f"{' [compact for ollama]' if compact else ''}"
    )

    # 4. بناء الـ prompt مع context من الـ Evaluator + البحث
    user_prompt = (
        shared
        + "\n\n"
        + build_market_prompt(
            title=state["title"],
            description=state["description"],
            evaluation_summary=eval_summary,
            evaluation_score=eval_score,
            strengths=strengths,
            reviewer_feedback=None,
            research_block=research_block,
        )
    )

    # 5. استدعاء الـ LLM للتحليل (عبر الـ wrapper فقط)
    result, log = await call_llm_structured(
        system_prompt=MARKET_ANALYST_SYSTEM,
        user_prompt=user_prompt,
        output_schema=MarketAnalysisResult,
        timeout_secs=45,
        mock_title=state["title"],
        max_tokens=4096,  # avoid finish_reason=length mid-JSON
    )

    # 6. تحويل النتيجة + إرفاق queries والمصادر الحقيقية
    result_dict = result.model_dump()
    market_size = result_dict["market_size"]
    if result_dict.get("market_size_is_assumption") and "assumption" not in market_size.lower():
        market_size = f"{market_size} (assumption)"

    grounded_insights = ensure_insights_grounded(
        result_dict.get("key_insights") or [],
        max_source_n=len(prompt_hits),
    )

    market_analysis: MarketOutput = {
        "market_size":       market_size,
        "top_competitors":   [
            {
                "name":        c["name"],
                "description": c.get("description") or "",
                "threat":      c.get("threat") or "medium",
            }
            for c in result_dict["top_competitors"]
        ],
        "opportunity_score": result_dict["opportunity_score"],
        "key_insights":      grounded_insights,
        "recommendation":    result_dict["recommendation"],
        "search_queries":    search_queries,
        # Same order/count as research_block indices [1]..[n]
        "sources": [
            {"title": h.title, "url": h.url, "snippet": h.snippet}
            for h in prompt_hits
        ],
        "snippets_screened": screened,
        "snippets_kept": kept,
        "low_evidence": low_evidence,
    }

    # 7. Langfuse generation log (تحليل السوق — المكالمة الأساسية)
    if trace_ctx:
        log_generation(
            trace_ctx=trace_ctx,
            span_id=span_id,
            name="llm_market_analysis",
            model=log.model,
            provider=log.provider,
            prompt_input=f"SYSTEM:\n{MARKET_ANALYST_SYSTEM}\n\nUSER:\n{user_prompt}",
            output=str(market_analysis),
            tokens_in=log.tokens_in + q_log.tokens_in,
            tokens_out=log.tokens_out + q_log.tokens_out,
            cost_eur=log.cost_eur + q_log.cost_eur,
            latency_ms=log.latency_ms + q_log.latency_ms,
            is_mock=(log.provider == "mock" or q_log.provider == "mock"),
        )
        if span:
            span.end()

    print(
        f"📊 Market Agent [{log.provider}/{log.model}] "
        f"'{state['title'][:40]}' → opportunity={market_analysis['opportunity_score']} "
        f"({log.latency_ms}ms)"
    )

    # نُسجّل مكالمة التحليل كـ llm_call_log الأساسي؛ queries تُحفظ في agent_output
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
        "finish_reason": log.finish_reason,
    }
    # مكالمة توليد الـ queries — تُحفظ أيضاً عبر حقل إضافي يقرأه الـ router إن وُجد
    llm_call_log_queries = {
        "stage_run_id":  state["stage_run_id"],
        "provider":      q_log.provider,
        "model":         q_log.model,
        "tokens_in":     q_log.tokens_in,
        "tokens_out":    q_log.tokens_out,
        "cost_eur":      q_log.cost_eur,
        "latency_ms":    q_log.latency_ms,
        "status":        q_log.status,
        "error_message": q_log.error_message,
        "finish_reason": q_log.finish_reason,
    }

    return {
        "market_analysis":   market_analysis,
        "llm_call_log":      llm_call_log,
        "llm_call_log_extra": llm_call_log_queries,
        "langfuse_trace_id": trace_ctx.trace_id if trace_ctx else None,
    }


# ── Node 2: Human Approval Gate (نفس الـ Pattern) ────────────

def human_approval_node(state: MarketAnalysisState) -> dict:
    """
    نفس interrupt() بالضبط كـ Evaluator.
    هذا هو Priority #1: Human approval before every stage transition.
    """
    decision = interrupt({
        "prompt":          "Please review the market analysis and decide:",
        "market_analysis": state["market_analysis"],
        "idea_title":      state["title"],
    })
    return {
        "human_decision": decision.get("decision"),
        "human_comment":  decision.get("comment", ""),
    }


# ── Node 3: Finalize ──────────────────────────────────────────

def finalize_node(state: MarketAnalysisState) -> dict:
    decision = state.get("human_decision", "unknown")
    print(f"✅ Market analysis decision for '{state['title'][:40]}': {decision}")
    return {}


# ── Build Graph ───────────────────────────────────────────────

def build_market_graph(checkpointer):
    """
    نفس بنية build_evaluator_graph بالضبط.
    يُثبت أن الـ pattern قابل للتكرار لأي agent.
    """
    builder = StateGraph(MarketAnalysisState)

    builder.add_node("analyze",        analyze_market_node)
    builder.add_node("human_approval", human_approval_node)
    builder.add_node("finalize",       finalize_node)

    builder.add_edge(START,            "analyze")
    builder.add_edge("analyze",        "human_approval")
    builder.add_edge("human_approval", "finalize")
    builder.add_edge("finalize",       END)

    return builder.compile(checkpointer=checkpointer)
