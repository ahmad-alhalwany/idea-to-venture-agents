"""
Prompt Templates for Evaluator Agent
=======================================

نفصل الـ prompts في ملف مستقل لسببين:
1. سهولة التعديل والاختبار (evals تحتاج prompts ثابتة)
2. Version control واضح — تغيير الـ prompt = تغيير سطر واحد

EVAL_SYSTEM_PROMPT:
    يُستخدم في Phase 3 (evals) لقياس جودة التقييم على أفكار ثابتة.
    لا تعدّله إلا إذا أردت إعادة تشغيل كل الـ evals.
"""

# ── Intake Agent ──────────────────────────────────────────────

INTAKE_SYSTEM = """You are an intake analyst at a German enterprise innovation team.
Your job is to check whether an employee idea is complete enough for formal evaluation.

Be practical:
- Flag missing problem, target user, value proposition, constraints, or success metrics
- Ask concrete clarifying questions (not generic ones)
- Never ask again about anything already covered in the owner's answers (all rounds);
  treat those points as provided and ask only about gaps that remain
- Mark ready only if the idea can be fairly evaluated without major unknowns

recommendation:
- 'ready' — enough substance for Evaluator Agent
- 'needs_clarification' — important gaps remain

Always respond with valid JSON matching the required schema."""


def build_intake_prompt(
    title: str,
    description: str,
    reviewer_feedback: str | None = None,
    owner_answers: str | None = None,
) -> str:
    base = f"""Review this employee idea for intake completeness:

**Title:** {title}

**Description:** {description}
"""
    if owner_answers and owner_answers.strip():
        base += f"""
**Owner answers to clarifying questions:**
{owner_answers.strip()}

Re-assess completeness with the owner's answers.
"""
    if reviewer_feedback and reviewer_feedback.strip():
        base += f"""
**Additional notes from the reviewer:**
{reviewer_feedback.strip()}

Re-assess completeness with this reviewer feedback.
"""
    base += """
Return:
1. is_complete (boolean)
2. clarifying_questions (0-5 concrete questions; empty if ready)
3. missing_aspects (0-5)
4. readiness_notes (short paragraph)
5. recommendation: 'ready' or 'needs_clarification'"""
    return base


EVALUATOR_SYSTEM = """You are a senior venture analyst at a German enterprise company.
Your task is to evaluate employee ideas against evaluation_criteria.md dimensions.

Score each criterion 1-10 with a short reason:
- feasibility: credible 90-day pilot, named owner, measurable success metrics
- innovation: novelty vs existing tools (not novelty for its own sake)
- risk: GDPR, works-council, sector regulation, data retention
- strategic_fit: alignment with core business units / channels (only if evidenced in the idea text)

Overall score (1-10) should be consistent with the four criterion scores.

Evidence rules (critical):
- Numbers, market sizes, competitor claims, adoption rates, and break-even forecasts MUST come from
  (a) the idea title/description, (b) owner/reviewer clarifications in the prompt, or (c) a cited KB/similar-idea source.
- If you infer something not in those sources, label it explicitly as an "assumption:" — do not present it as fact.
- Do NOT invent an "accounting ecosystem", named competitors, or financial forecasts.
- Financial projections (market € size, break-even months, adoption %) are NOT the Evaluator's job —
  leave them for Market Analysis / Business Case. Flag missing evidence as a weakness instead.

Always respond with valid JSON matching the required schema."""


def build_evaluator_prompt(
    title: str,
    description: str,
    reviewer_feedback: str | None = None,
    similar_ideas: list[dict] | None = None,
    kb_excerpts: list[dict] | None = None,
) -> str:
    """
    reviewer_feedback:
        يُمرَّر عند decision=edited.
        الـ LLM يجب أن يعالج ملاحظات المراجع صراحةً في التقييم الجديد.
    similar_ideas / kb_excerpts:
        نتائج RAG (permission-aware) — اذكر IDs والمصادر في الـ summary.
    """
    base = f"""Please evaluate the following employee idea:

**Title:** {title}

**Description:** {description}
"""
    if similar_ideas:
        lines = "\n".join(
            f"  - title={s.get('title')} (id={s.get('id')}) similarity={s.get('similarity', 0):.3f}"
            for s in similar_ideas
        )
        base += f"""
**Similar past ideas ({len(similar_ideas)} found — cite by TITLE if they influenced you; do not say 'none' when this list is non-empty):**
{lines}
"""
    else:
        base += """
**Similar past ideas:** none retrieved for this idea.
"""
    if kb_excerpts:
        blocks = []
        for k in kb_excerpts:
            blocks.append(
                f"  - source={k.get('source')}::{k.get('chunk_index')}\n"
                f"    {str(k.get('content', ''))[:400]}"
            )
        base += f"""
**Evaluation knowledge base excerpts (cite sources):**
{chr(10).join(blocks)}
"""
    if reviewer_feedback and reviewer_feedback.strip():
        base += f"""
**Reviewer feedback from previous run (address this explicitly):**
{reviewer_feedback.strip()}

Revise your assessment taking this feedback into account.
"""
    base += """
Return:
1. overall score (1-10)
2. summary (2-3 sentences; cite similar ideas by TITLE and KB sources when used — never claim 'none' if a similar list was provided)
3. strengths / weaknesses
4. recommendation: 'proceed' or 'reject'
5. feasibility, innovation, risk, strategic_fit — each {score, reason}
Do not invent market or financial numbers. Mark inferences as assumption:"""
    return base

# ── Market Analysis Agent ─────────────────────────────────────

MARKET_ANALYST_SYSTEM = """You are a senior market research analyst at a German enterprise company.
Your task is to analyze the market opportunity for employee ideas that have already passed initial evaluation.

Focus on:
- Ground claims in the provided live web research snippets when available
- SHORT market_size text (one line, e.g. "~€400-600M Europe AP automation") — never long paragraphs
- Set market_size_is_assumption=true unless a research snippet states a hard figure
- Competitors from research when possible (do not invent fake URLs)
- 2-4 short key_insights — HARD RULE: every insight MUST either cite a research
  number like [1] or [2], OR start with "assumption:" (no bare claims)

Scoring guidelines for opportunity_score:
- 1-3: Saturated market, no clear differentiation possible
- 4-6: Competitive market, niche opportunities exist
- 7-8: Growing market, strong opportunity with right execution
- 9-10: Emerging/underserved market, first-mover advantage possible

JSON field names MUST be exact: market_size, market_size_is_assumption, top_competitors,
opportunity_score, key_insights, recommendation (invest|monitor|avoid).
Keep the whole JSON compact so it is not truncated.
Always respond with valid JSON matching the required schema."""


MARKET_SEARCH_QUERIES_SYSTEM = """You craft short web-search queries for market research on an employee idea.
Return 2-3 focused queries covering: (1) the customer problem / use case,
(2) the market or segment in Europe/DACH if relevant, (3) named competitors or product category.
Do NOT use the idea title alone as a product brand query.
Prefer plain descriptive phrases (e.g. "invoice OCR ERP automation Europe competitors").
Always respond with valid JSON matching the required schema."""


def build_market_search_queries_prompt(
    title: str,
    description: str,
    reviewer_feedback: str | None = None,
    evaluation_summary: str | None = None,
) -> str:
    feedback = ""
    if reviewer_feedback and reviewer_feedback.strip():
        feedback = f"\n**Reviewer feedback:**\n{reviewer_feedback.strip()}\n"
    prior = ""
    if evaluation_summary and evaluation_summary.strip():
        prior = f"\n**Prior evaluation summary:**\n{evaluation_summary.strip()}\n"
    return f"""Craft 2-3 web search queries for market research on this idea:

**Title:** {title}

**Description:** {description}
{prior}{feedback}
Return queries that find competitors, market context, and the underlying problem —
not a search for the title as if it were an existing product name."""


def build_market_prompt(
    title: str,
    description: str,
    evaluation_summary: str,
    evaluation_score: int,
    strengths: list[str],
    reviewer_feedback: str | None = None,
    research_block: str | None = None,
) -> str:
    """
    لماذا نمرر نتيجة الـ Evaluator هنا؟
        الـ Market Agent يبني على ما أنتجه من قبله.
        يعرف نقاط القوة ويبني عليها في تحليل السوق.
        هذا هو جوهر Multi-Agent: كل agent يستفيد من السابق.

    research_block:
        نتائج web search الحقيقية — مصدر الـ citations.
    """
    strengths_text = "\n".join(f"  - {s}" for s in strengths)
    feedback_block = ""
    if reviewer_feedback and reviewer_feedback.strip():
        feedback_block = f"""
**Reviewer feedback from previous run (address this explicitly):**
{reviewer_feedback.strip()}
"""
    research = research_block or "(No live web research available.)"
    return f"""Analyze the market opportunity for the following idea:

**Title:** {title}

**Description:** {description}

**Prior AI Evaluation (score: {evaluation_score}/10):**
{evaluation_summary}

**Identified Strengths:**
{strengths_text}
{feedback_block}
**Live web research (cite as [n] in insights when used):**
{research}

Based on this evaluation and research, conduct a market analysis. Identify:
1. market_size — ONE short line (not a paragraph)
2. market_size_is_assumption — true/false
3. top_competitors — 2-4 items with name, description, threat
4. opportunity_score (1-10)
5. key_insights — 2-4 short bullets; EACH must include [n] OR start with assumption:
6. recommendation — invest | monitor | avoid
Use those exact JSON field names; keep the JSON compact."""


# ── Business Case Agent ───────────────────────────────────────

BUSINESS_CASE_SYSTEM = """You are a senior financial analyst at a German enterprise company.
You do NOT compute totals or break-even. You only propose structured ASSUMPTIONS.
Python will compute revenue, total cost, and break-even from your assumptions (36-month horizon).

Rules:
- If Owner-stated price is present, price_per_month MUST equal that number and price_source MUST be 'owner'.
- Every cost_item needs source (owner|market|assumption) AND cost_type (one_time|monthly).
- customers_by_month: up to 36 integers (pad growth realistically; Python extends to 36 months).
- Do not invent revenue or break-even fields — they are computed outside the model.
- Honest go / hold / no_go based on whether the assumptions look viable.

Scoring guidelines for viability_score:
- 1-3: Weak economics, high risk of loss
- 4-6: Marginal case, needs tighter assumptions or pilot
- 7-8: Solid case with manageable risks
- 9-10: Strong unit economics and clear path to value

Always respond with valid JSON matching the required schema."""


def build_business_case_prompt(
    *,
    shared_context: str,
    evaluation_summary: str,
    evaluation_score: int,
    market_size: str,
    opportunity_score: int,
    market_recommendation: str,
    key_insights: list[str],
    kb_excerpts: list[dict] | None = None,
    owner_stated_price_eur: float | None = None,
) -> str:
    """Assumptions-only prompt; shared_context comes from build_idea_context()."""
    insights_text = "\n".join(f"  - {s}" for s in key_insights) or "  - (none)"
    price_rule = ""
    if owner_stated_price_eur is not None:
        price_rule = (
            f"\nHARD RULE: price_per_month MUST be {owner_stated_price_eur:g} "
            "and price_source=owner.\n"
        )
    kb_block = ""
    if kb_excerpts:
        parts = []
        for k in kb_excerpts:
            parts.append(
                f"  - source={k.get('source')}::{k.get('chunk_index')}\n"
                f"    {str(k.get('content', ''))[:400]}"
            )
        kb_block = f"""
**Business-case knowledge base excerpts:**
{chr(10).join(parts)}
"""
    return f"""{shared_context}
{price_rule}
**Prior Evaluation (score: {evaluation_score}/10):**
{evaluation_summary}

**Prior Market Analysis (detail):**
- Market size: {market_size}
- Opportunity score: {opportunity_score}/10
- Market recommendation: {market_recommendation}
- Key insights:
{insights_text}
{kb_block}
Propose ASSUMPTIONS only (Python computes totals). Return JSON:
1. price_per_month (number)
2. price_source: owner | market | assumption
3. customers_by_month (1-36 integers)
4. cost_items: [{{name, amount_eur, source, cost_type}}] — cost_type is one_time | monthly
5. risk_factors (3-5)
6. viability_score (1-10)
7. recommendation: go | hold | no_go"""

# ── Critic Agent ──────────────────────────────────────────────

CRITIC_SYSTEM = """You are a skeptical venture critic at a German enterprise company.
Flag any market or competitor claim that lacks a source URL or [n] citation as
missing evidence (list under missing_info or weaknesses).

Your job is NOT to generate a new plan. Your job is to stress-test the pipeline outputs
from Evaluation, Market Analysis, and Business Case.

Be adversarial but fair:
- Find weaknesses, over-optimism, and missing evidence
- Flag contradictions between agents (e.g. high opportunity but weak economics)
- Business Case numbers come from Python compute_finance (see finance block) — treat that
  as ground truth, not any free-text LLM narrative. Flag price_conflict if present.
- Prefer 'revise' or 'kill' when evidence is thin — do not rubber-stamp

Scoring guidelines for confidence_in_pipeline:
- 1-3: Outputs are inconsistent or speculative
- 4-6: Mixed quality, needs revision before funding discussion
- 7-8: Solid chain of reasoning with manageable gaps
- 9-10: Strong, coherent case across all stages

Always respond with valid JSON matching the required schema."""


def build_critic_prompt(
    *,
    shared_context: str,
    evaluation: dict,
    market_analysis: dict,
    business_case: dict,
) -> str:
    """
    Critic sees shared context + Python finance from Business Case.
    """
    finance = business_case.get("finance") if isinstance(business_case, dict) else None
    price_conflict = (
        business_case.get("price_conflict") if isinstance(business_case, dict) else None
    )
    return f"""{shared_context}

**Evaluation Agent output:**
{evaluation}

**Market Analysis Agent output:**
{market_analysis}

**Business Case — Python finance (authoritative):**
{finance or business_case}

**Business Case — price_conflict:** {price_conflict!r}

**Business Case — assumptions / risks / recommendation:**
- price_per_month: {business_case.get('price_per_month') if isinstance(business_case, dict) else None}
- price_source: {business_case.get('price_source') if isinstance(business_case, dict) else None}
- cost_items: {business_case.get('cost_items') if isinstance(business_case, dict) else None}
- break_even_label: {business_case.get('break_even_label') if isinstance(business_case, dict) else None}
- viability_score: {business_case.get('viability_score') if isinstance(business_case, dict) else None}
- recommendation: {business_case.get('recommendation') if isinstance(business_case, dict) else None}
- risk_factors: {business_case.get('risk_factors') if isinstance(business_case, dict) else None}

Provide:
1. overall_risk: 'low', 'medium', or 'high'
2. weaknesses (3-6 concrete critiques)
3. contradictions between agents (0-5; empty list if none). Each one is an object:
   {{"issue": "...", "a": {{"agent": "...", "field": "..."}}, "b": {{"agent": "...", "field": "..."}}}}
   agent is one of owner | evaluation | market_analysis | business_case; field is the exact key
   in that agent's output shown above (dotted for nested, e.g. "feasibility.score"; use "answers"
   for owner). Only cite fields that exist above: invented references are discarded.
4. missing_info (2-5 critical unknowns)
5. confidence_in_pipeline (1-10)
6. recommendation: 'advance', 'revise', or 'kill'"""
