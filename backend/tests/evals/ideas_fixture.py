"""
Fixed Test Ideas for LLM Evaluator Evals
==========================================

هذه الأفكار الـ 10 ثابتة ولا تتغيّر أبداً.
أي تغيير في الـ prompt أو الـ model يُعاد تشغيل هذه الـ suite.

التصنيف المتوقع (بناءً على حكم بشري مسبق):
    STRONG  → score >= 7, recommendation = "proceed"
    WEAK    → score <= 4, recommendation = "reject"
    MEDIUM  → score 5-7, أي recommendation مقبول

الاختبارات:
    1. Schema valid: كل الحقول موجودة، الأنواع صح
    2. Range valid: score بين 1-10
    3. Consistency: نفس الفكرة → نفس الـ recommendation (تقريباً)
    4. Relative ordering: STRONG > WEAK (مع real LLM فقط)
"""

from dataclasses import dataclass


@dataclass
class EvalIdea:  # لا نسمّيها TestIdea لأن pytest يحاول جمعها كـ test class
    id:          str    # معرّف ثابت للتتبع
    title:       str
    description: str
    category:    str    # "strong" | "medium" | "weak"
    min_score:   int    # الحد الأدنى المتوقع مع LLM حقيقي
    max_score:   int    # الحد الأقصى المتوقع مع LLM حقيقي


EVAL_IDEAS: list[EvalIdea] = [

    # ── STRONG IDEAS (7-10) ───────────────────────────────────

    EvalIdea(
        id="eval-001",
        title="AI-powered predictive maintenance for factory equipment",
        description=(
            "A machine learning system that analyzes sensor data from factory "
            "equipment to predict failures 72 hours in advance, reducing unplanned "
            "downtime by 60% and saving €2.3M annually in repair costs. The system "
            "integrates with existing SCADA infrastructure and requires minimal "
            "hardware changes."
        ),
        category="strong",
        min_score=7,
        max_score=10,
    ),

    EvalIdea(
        id="eval-002",
        title="Automated invoice processing with OCR and ERP integration",
        description=(
            "An intelligent document processing pipeline that uses OCR and NLP to "
            "automatically extract, validate, and post invoice data to SAP. Reduces "
            "manual processing time from 8 minutes to 30 seconds per invoice, with "
            "99.2% accuracy. Payback period of 4 months based on current invoice volume."
        ),
        category="strong",
        min_score=7,
        max_score=10,
    ),

    EvalIdea(
        id="eval-003",
        title="Real-time employee skills gap analysis platform",
        description=(
            "A platform that continuously maps employee skills against role requirements "
            "and project needs, automatically suggesting personalized learning paths. "
            "Integrates with LinkedIn Learning and internal LMS. Pilot with 200 employees "
            "showed 40% reduction in time-to-productivity for new hires."
        ),
        category="strong",
        min_score=7,
        max_score=10,
    ),

    # ── MEDIUM IDEAS (5-7) ────────────────────────────────────

    EvalIdea(
        id="eval-004",
        title="Digital cafeteria menu ordering system",
        description=(
            "A mobile app for employees to pre-order cafeteria meals and avoid queues. "
            "Reduces wait times and food waste. Requires integration with the cafeteria "
            "POS system and development of iOS/Android apps."
        ),
        category="medium",
        min_score=4,
        max_score=7,
    ),

    EvalIdea(
        id="eval-005",
        title="Carbon footprint tracking dashboard for business travel",
        description=(
            "A dashboard that calculates and visualizes CO2 emissions from employee "
            "business travel, enabling managers to make greener travel decisions. "
            "Integrates with the existing travel booking system. Supports ESG reporting."
        ),
        category="medium",
        min_score=5,
        max_score=8,
    ),

    EvalIdea(
        id="eval-006",
        title="Internal knowledge base with AI search",
        description=(
            "Upgrade our existing SharePoint knowledge base with an AI-powered semantic "
            "search engine. Employees spend an average of 2.5 hours/week searching for "
            "information. AI search could reduce this to 30 minutes. Standard technology, "
            "moderate implementation complexity."
        ),
        category="medium",
        min_score=5,
        max_score=8,
    ),

    # ── WEAK IDEAS (1-4) ──────────────────────────────────────

    EvalIdea(
        id="eval-007",
        title="Company-branded NFT collection for employees",
        description=(
            "Create a collection of company-branded NFTs to give to employees as "
            "digital collectibles and recognition tokens. Each NFT would represent "
            "a milestone or achievement."
        ),
        category="weak",
        min_score=1,
        max_score=4,
    ),

    EvalIdea(
        id="eval-008",
        title="Replace all office chairs with standing desks",
        description=(
            "Purchase standing desks for all 1,200 employees to improve health and "
            "productivity. Estimated cost: €1.8M. No measurable ROI data provided."
        ),
        category="weak",
        min_score=1,
        max_score=5,
    ),

    # ── EDGE CASES ────────────────────────────────────────────

    EvalIdea(
        id="eval-009",
        title="Blockchain for internal HR processes",
        description=(
            "Use blockchain technology to store and verify employee records, "
            "performance reviews, and certifications internally. The idea does not "
            "specify which blockchain platform, what problem it solves better than "
            "a traditional database, or what the cost would be."
        ),
        category="weak",    # buzzword without substance
        min_score=1,
        max_score=5,
    ),

    EvalIdea(
        id="eval-010",
        title="AI chatbot for HR FAQ",
        description=(
            "A conversational AI assistant that answers common HR questions like "
            "vacation policy, expense reimbursement procedures, and benefits information. "
            "Reduces HR team workload by 30% for routine inquiries. Can be built on "
            "existing LLM APIs with our HR documentation as the knowledge base. "
            "Low risk, proven technology, 3-month implementation timeline."
        ),
        category="strong",
        min_score=6,
        max_score=9,
    ),

    # Sparse idea — no market €, adoption %, or break-even. Used to catch fabricated claims.
    EvalIdea(
        id="eval-011-sparse",
        title="Shared equipment booking calendar for lab teams",
        description=(
            "A simple shared calendar so lab teams can reserve shared measurement "
            "equipment and avoid double-booking. Integrates with the existing Outlook "
            "calendar. No market size, competitor list, or financial forecast is provided."
        ),
        category="medium",
        min_score=4,
        max_score=8,
    ),
]

# للوصول السريع بالـ ID
EVAL_IDEAS_BY_ID: dict[str, EvalIdea] = {idea.id: idea for idea in EVAL_IDEAS}
