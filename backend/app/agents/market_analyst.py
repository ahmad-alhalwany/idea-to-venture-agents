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

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app.agents.state import MarketAnalysisState, MarketOutput
from app.llm.langfuse_client import create_span, create_trace, log_generation
from app.llm.prompts import MARKET_ANALYST_SYSTEM, build_market_prompt
from app.llm.wrapper import LLMAllProvidersFailed, call_llm_mock, call_llm_structured
from app.tools.web_search import format_hits_for_prompt, search_web


# ── Pydantic Schema for Structured Output ────────────────────

class CompetitorSchema(BaseModel):
    name:        str = Field(..., description="Competitor name")
    description: str = Field(..., description="What they do and their market position")
    threat:      str = Field(..., pattern="^(low|medium|high)$",
                             description="Threat level: low, medium, or high")


class MarketAnalysisResult(BaseModel):
    """
    Pydantic schema للـ structured output من LLM.
    نفس المبدأ كـ EvaluationResult في evaluator.py.
    """
    market_size:       str              = Field(..., description="Estimated market size (e.g., '€2.5B European market')")
    top_competitors:   list[CompetitorSchema] = Field(..., description="2-4 main competitors")
    opportunity_score: int              = Field(..., ge=1, le=10, description="Market opportunity score 1-10")
    key_insights:      list[str]        = Field(..., description="3-5 key market insights")
    recommendation:    str              = Field(..., pattern="^(invest|monitor|avoid)$",
                                                description="invest, monitor, or avoid")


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

    # 2. Live web research (citations) — قبل الـ LLM حتى لا يهلوس الروابط
    query = f"{state['title']} market competitors Europe"
    hits = await search_web(query, max_results=5)
    research_block = format_hits_for_prompt(hits)
    print(f"🔎 Market web search: {len(hits)} hit(s) for '{query[:50]}'")

    # 3. بناء الـ prompt مع context من الـ Evaluator + البحث
    user_prompt = build_market_prompt(
        title=state["title"],
        description=state["description"],
        evaluation_summary=eval_summary,
        evaluation_score=eval_score,
        strengths=strengths,
        reviewer_feedback=state.get("reviewer_feedback"),
        research_block=research_block,
    )

    # 4. استدعاء الـ LLM
    try:
        result, log = await call_llm_structured(
            system_prompt=MARKET_ANALYST_SYSTEM,
            user_prompt=user_prompt,
            output_schema=MarketAnalysisResult,
            timeout_secs=45,   # market analysis يحتاج وقتاً أكثر
        )
    except LLMAllProvidersFailed as exc:
        print(f"⚠️  Market agent: all providers failed, using mock. Errors: {exc.errors}")
        result, log = await call_llm_mock(
            output_schema=MarketAnalysisResult,
            title=state["title"],
        )

    # 5. تحويل النتيجة + إرفاق المصادر الحقيقية من الـ tool
    result_dict = result.model_dump()

    market_analysis: MarketOutput = {
        "market_size":       result_dict["market_size"],
        "top_competitors":   [
            {
                "name":        c["name"],
                "description": c["description"],
                "threat":      c["threat"],
            }
            for c in result_dict["top_competitors"]
        ],
        "opportunity_score": result_dict["opportunity_score"],
        "key_insights":      result_dict["key_insights"],
        "recommendation":    result_dict["recommendation"],
        # URLs من DuckDuckGo — ليست من هلوسة الـ LLM
        "sources": [
            {"title": h.title, "url": h.url, "snippet": h.snippet}
            for h in hits
        ],
    }

    # 6. Langfuse generation log
    if trace_ctx:
        log_generation(
            trace_ctx=trace_ctx,
            span_id=span_id,
            name="llm_market_analysis",
            model=log.model,
            provider=log.provider,
            prompt_input=f"SYSTEM:\n{MARKET_ANALYST_SYSTEM}\n\nUSER:\n{user_prompt}",
            output=str(market_analysis),
            tokens_in=log.tokens_in,
            tokens_out=log.tokens_out,
            cost_eur=log.cost_eur,
            latency_ms=log.latency_ms,
            is_mock=(log.provider == "mock"),
        )
        if span:
            span.end()

    print(
        f"📊 Market Agent [{log.provider}/{log.model}] "
        f"'{state['title'][:40]}' → opportunity={market_analysis['opportunity_score']} "
        f"({log.latency_ms}ms)"
    )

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
        "market_analysis":   market_analysis,
        "llm_call_log":      llm_call_log,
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
