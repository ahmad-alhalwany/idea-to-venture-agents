"""
LangGraph States — كل الـ agents في مكان واحد
================================================

لماذا TypedDict وليس Pydantic؟
    LangGraph يتطلب TypedDict لأنه يحتاج أن يقرأ ويكتب
    في الـ state كـ dict عادي (للـ checkpointing).
    Pydantic يعمل مع LangGraph لكن TypedDict أبسط وأسرع.

    ما هو الـ state؟
    مجموع كل المعلومات التي يحتاجها الـ graph في أي نقطة.
    كل node يقرأ منه ويكتب فيه — مثل shared memory.

نمط التصميم (مهم للمقابلة):
    كل Agent له:
    - Output TypedDict (ما يُنتجه الـ LLM)
    - State TypedDict  (كل ما يحتاجه الـ graph)
    - State يتضمن Output من الـ agents السابقين
      (هكذا يبني كل agent على نتيجة من قبله)
"""

from typing import NotRequired, Optional, TypedDict


# ══════════════════════════════════════════════════════════════
# Intake Agent
# ══════════════════════════════════════════════════════════════

class IntakeOutput(TypedDict):
    """فحص اكتمال الفكرة قبل التقييم."""
    is_complete:            bool
    clarifying_questions:   list[str]
    missing_aspects:        list[str]
    readiness_notes:        str
    recommendation:         str   # "ready" | "needs_clarification"
    still_incomplete:       bool  # بعد جولتين أسئلة بدون اكتمال → reviewer


class IntakeState(TypedDict):
    idea_id:      str
    owner_id:     str
    stage_run_id: str
    title:        str
    description:  str
    reviewer_feedback: Optional[str]  # ملاحظات المراجع عند edit (مسار منفصل)
    owner_answers: Optional[str]      # أجوبة الـ owner على clarifying questions
    owner_stated_price_eur: Optional[float]  # سعر منظم مُستخرج من الأجوبة
    clarification_round: int          # عدد جولات أجوبة الـ owner (max 2)

    intake_result:     Optional[IntakeOutput]
    llm_call_log:      Optional[dict]
    human_decision:    Optional[str]
    human_comment:     Optional[str]
    error:             Optional[str]
    langfuse_trace_id: Optional[str]


class CriterionScoreDict(TypedDict):
    score: int
    reason: str


class SimilarIdeaRef(TypedDict):
    id: str
    title: str


class EvaluationOutput(TypedDict):
    """
    الناتج المنظَّم من LLM.
    نستخدم Pydantic مع LLM لاحقاً — هنا TypedDict لأنه داخل state.
    """
    score: int               # 1-10 overall
    summary: str             # ملخص التقييم بجملة أو جملتين
    strengths: list[str]     # نقاط القوة
    weaknesses: list[str]    # نقاط الضعف
    recommendation: str      # "proceed" أو "reject"
    feasibility: CriterionScoreDict
    innovation: CriterionScoreDict
    risk: CriterionScoreDict
    strategic_fit: CriterionScoreDict
    # RAG (يُحقَن بعد الاسترجاع — ليس بالضرورة من الـ LLM)
    similar_idea_ids: list[str]
    similar_ideas: list[SimilarIdeaRef]
    kb_sources: list[str]


class EvaluatorState(TypedDict):
    """
    الـ state الكاملة للـ Evaluator graph.
    تُحفظ في الـ checkpointer في PostgreSQL.

    المتغيرات التي تبدأ None وتُملأ أثناء التشغيل:
        evaluation      → يُملأ بعد node "evaluate"
        llm_call_log    → بيانات استدعاء الـ LLM (للـ DB logging)
        human_decision  → يُملأ بعد interrupt() وموافقة البشر
        human_comment   → اختياري، تعليق الـ reviewer
        error           → إذا فشل أي شيء
    """
    # Input — يُمرَّر عند بدء الـ graph
    idea_id:      str
    owner_id:     str
    stage_run_id: str   # للربط مع llm_calls table
    title:        str
    description:  str
    # من يُشغّل الـ agent — لـ RLS على similar ideas
    viewer_id:    Optional[str]
    viewer_role:  Optional[str]
    # تعليق الـ reviewer عند decision=edited → يُمرَّر لإعادة التقييم
    reviewer_feedback: Optional[str]
    owner_answers: Optional[str]
    owner_stated_price_eur: Optional[float]

    # Output من الـ LLM node
    evaluation:   Optional[EvaluationOutput]

    # LLM call metadata — تُحفظ في llm_calls table بعد ainvoke()
    # dict لأن LangGraph checkpointer يتعامل مع dicts بسهولة
    llm_call_log: Optional[dict]

    # Input من البشر بعد الـ interrupt()
    human_decision: Optional[str]   # "approved" | "rejected" | "edited"
    human_comment:  Optional[str]

    # للـ error handling
    error: Optional[str]

    # Langfuse trace context — يُمرَّر بين nodes لربط الـ spans
    # None إذا كان Langfuse غير مُهيَّأ (graceful degradation)
    langfuse_trace_id: Optional[str]


# ══════════════════════════════════════════════════════════════
# Market Analysis Agent
# ══════════════════════════════════════════════════════════════

class CompetitorInfo(TypedDict):
    """معلومات عن منافس واحد."""
    name:        str
    description: str
    threat:      str   # "low" | "medium" | "high"


class SourceInfo(TypedDict):
    """مصدر من web search — URL حقيقي من الـ tool وليس اختراع LLM."""
    title:   str
    url:     str
    snippet: str


class MarketOutput(TypedDict):
    """
    الناتج المنظَّم من Market Analysis Agent.

    market_size:       حجم السوق المقدَّر (string وليس number — المصدر غالباً مقدَّر)
    top_competitors:   أبرز المنافسين (2-4)
    opportunity_score: 1-10 كم الفرصة كبيرة؟
    key_insights:      أهم الاستنتاجات (3-5 نقاط)
    recommendation:    "invest" | "monitor" | "avoid"
    search_queries:    استعلامات الـ LLM قبل DuckDuckGo
    sources:           نتائج DuckDuckGo الفعلية (citations)
    """
    market_size:       str
    top_competitors:   list[CompetitorInfo]
    opportunity_score: int
    key_insights:      list[str]
    recommendation:    str
    search_queries:    list[str]
    sources:           list[SourceInfo]
    # Set when the guardrail drops more than half of the web snippets (or all of them).
    snippets_screened: NotRequired[int]
    snippets_kept:     NotRequired[int]
    low_evidence:      NotRequired[bool]


class MarketAnalysisState(TypedDict):
    """
    الـ state الكاملة للـ Market Analysis graph.

    llm_call_log_extra: مكالمة توليد search queries (اختيارية)

    الفرق الجوهري عن EvaluatorState:
        يتضمن `evaluation` (نتيجة الـ agent السابق)
        هذا هو قلب فكرة Multi-Agent:
        كل agent يبني على ما أنتجه من قبله.
    """
    # Input — نفس الـ Evaluator + نتيجة التقييم
    idea_id:      str
    owner_id:     str
    stage_run_id: str
    title:        str
    description:  str
    evaluation:   Optional[EvaluationOutput]   # ← من الـ Evaluator Agent
    reviewer_feedback: Optional[str]
    owner_answers: Optional[str]
    owner_stated_price_eur: Optional[float]

    # Output من هذا الـ Agent
    market_analysis:    Optional[MarketOutput]
    llm_call_log:       Optional[dict]
    llm_call_log_extra: Optional[dict]  # search-queries LLM call

    # Human approval gate (نفس الـ Pattern)
    human_decision: Optional[str]
    human_comment:  Optional[str]

    error:             Optional[str]
    langfuse_trace_id: Optional[str]


# ══════════════════════════════════════════════════════════════
# Business Case Agent
# ══════════════════════════════════════════════════════════════

class CostItemInfo(TypedDict):
    name: str
    amount_eur: float
    source: str  # owner | market | assumption
    cost_type: str  # one_time | monthly


class BusinessCaseOutput(TypedDict):
    """
    الناتج: افتراضات من الـ LLM + أرقام محسوبة في Python.
    estimated_* و break_even_* دائماً من compute_finance().
    finance: dict كامل للـ Critic.
    """
    estimated_cost_eur:    str
    estimated_revenue_yr1: str
    break_even_months:     Optional[int]
    break_even_label:      str
    key_assumptions:       list[str]
    risk_factors:          list[str]
    viability_score:       int
    recommendation:        str
    price_per_month:       float
    price_source:          str
    customers_by_month:    list[int]
    cost_items:            list[CostItemInfo]
    computed_by:           str
    finance:               dict
    price_conflict:        Optional[str]
    owner_stated_price_eur: Optional[float]
    source_downgrades:     list[str]  # source=owner claims not found in owner answers


class BusinessCaseState(TypedDict):
    """يستقبل evaluation + market_analysis + owner_answers."""
    idea_id:      str
    owner_id:     str
    stage_run_id: str
    title:        str
    description:  str
    viewer_id:    Optional[str]
    viewer_role:  Optional[str]
    evaluation:      Optional[EvaluationOutput]
    market_analysis: Optional[MarketOutput]
    owner_answers:     Optional[str]
    owner_stated_price_eur: Optional[float]
    reviewer_feedback: Optional[str]

    business_case:     Optional[BusinessCaseOutput]
    llm_call_log:      Optional[dict]
    human_decision:    Optional[str]
    human_comment:     Optional[str]
    error:             Optional[str]
    langfuse_trace_id: Optional[str]


# ══════════════════════════════════════════════════════════════
# Critic Agent
# ══════════════════════════════════════════════════════════════

class CriticOutput(TypedDict):
    """
    مراجعة عدائية لمخرجات الوكلاء السابقين.
    ليس agent إنتاج — هدفه كشف نقاط الضعف والتناقضات.
    """
    overall_risk:            str          # "low" | "medium" | "high"
    weaknesses:              list[str]
    contradictions:          list[dict]   # {issue, a: {agent, field}, b: {agent, field}}
    missing_info:            list[str]
    confidence_in_pipeline:  int          # 1-10
    recommendation:          str          # "advance" | "revise" | "kill"


class CriticState(TypedDict):
    """يجمع مخرجات Evaluator + Market + Business Case للمراجعة."""
    idea_id:      str
    owner_id:     str
    stage_run_id: str
    title:        str
    description:  str
    evaluation:      Optional[EvaluationOutput]
    market_analysis: Optional[MarketOutput]
    business_case:   Optional[BusinessCaseOutput]
    reviewer_feedback: Optional[str]
    owner_answers: Optional[str]
    owner_stated_price_eur: Optional[float]

    critique:          Optional[CriticOutput]
    llm_call_log:      Optional[dict]
    human_decision:    Optional[str]
    human_comment:     Optional[str]
    error:             Optional[str]
    langfuse_trace_id: Optional[str]
