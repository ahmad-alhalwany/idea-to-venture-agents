"""
Seed 2–3 fully browsable example ideas (zero LLM to view).

Usage (from backend/):
  python -m scripts.seed_example_runs
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, text

from app.core.security import hash_password
from app.db.models import (
    Approval,
    ApprovalDecision,
    EvidenceClaim,
    Idea,
    IdeaStage,
    LlmCall,
    LlmCallStatus,
    StageRun,
    StageRunStatus,
    User,
    UserRole,
)
from app.db.session import MigrationsSessionLocal, migrations_engine

EXAMPLE_OWNER_EMAIL = "examples@demo.local"
PASSWORD = "DemoPass123!"

EXAMPLES = [
    {
        "title": "Smart invoice OCR for workshops",
        "description": (
            "OCR + ERP posting for German automotive workshops. "
            "Owner price €49/month. Target: mid-size garages in DACH."
        ),
        "stage": IdeaStage.VENTURE_READY.value,
        "market_size": "~€400-600M Europe AP automation (assumption)",
        "recommendation_path": "invest → go → advance",
    },
    {
        "title": "Shift-handover voice notes for factory floors",
        "description": (
            "Mobile app that turns spoken shift notes into structured tickets "
            "for the next team. Pilot with 2 production lines."
        ),
        "stage": IdeaStage.BUSINESS_CASE.value,
        "market_size": "~€80M niche industrial comms (assumption)",
        "recommendation_path": "monitor → hold",
    },
    {
        "title": "Cafeteria menu personalization",
        "description": (
            "Recommend lunch options from badge history. Weak ROI story — "
            "kept as a weak example for Critic revise/kill demos."
        ),
        "stage": IdeaStage.CRITIC.value,
        "market_size": "Unclear / internal-only (assumption)",
        "recommendation_path": "avoid → no_go → revise",
    },
]


async def upsert_example_owner() -> User:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            existing = (
                await session.execute(
                    select(User).where(User.email == EXAMPLE_OWNER_EMAIL)
                )
            ).scalar_one_or_none()
            if existing:
                existing.hashed_password = hash_password(PASSWORD)
                existing.is_active = True
                existing.deleted_at = None
                session.expunge(existing)
                return existing
            u = User(
                email=EXAMPLE_OWNER_EMAIL,
                hashed_password=hash_password(PASSWORD),
                full_name="Example Catalog Owner",
                role=UserRole.OWNER.value,
                is_guest=False,
            )
            session.add(u)
            await session.flush()
            session.expunge(u)
            return u


async def _clear_old_examples(owner_id: uuid.UUID) -> None:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            await session.execute(
                text(
                    """
                    DELETE FROM evidence_claims WHERE idea_id IN
                      (SELECT id FROM ideas WHERE owner_id = :uid AND is_example = true)
                    """
                ),
                {"uid": owner_id},
            )
            await session.execute(
                text(
                    """
                    DELETE FROM guardrail_events WHERE idea_id IN
                      (SELECT id FROM ideas WHERE owner_id = :uid AND is_example = true)
                    """
                ),
                {"uid": owner_id},
            )
            await session.execute(
                text(
                    """
                    DELETE FROM approvals WHERE idea_id IN
                      (SELECT id FROM ideas WHERE owner_id = :uid AND is_example = true)
                    """
                ),
                {"uid": owner_id},
            )
            await session.execute(
                text(
                    """
                    DELETE FROM llm_calls WHERE stage_run_id IN (
                      SELECT sr.id FROM stage_runs sr
                      JOIN ideas i ON i.id = sr.idea_id
                      WHERE i.owner_id = :uid AND i.is_example = true
                    )
                    """
                ),
                {"uid": owner_id},
            )
            await session.execute(
                text(
                    """
                    DELETE FROM stage_runs WHERE idea_id IN
                      (SELECT id FROM ideas WHERE owner_id = :uid AND is_example = true)
                    """
                ),
                {"uid": owner_id},
            )
            await session.execute(
                text(
                    "DELETE FROM ideas WHERE owner_id = :uid AND is_example = true"
                ),
                {"uid": owner_id},
            )


def _pipeline_stages_up_to(final: str) -> list[str]:
    order = [
        IdeaStage.INTAKE.value,
        IdeaStage.EVALUATION.value,
        IdeaStage.MARKET_ANALYSIS.value,
        IdeaStage.BUSINESS_CASE.value,
        IdeaStage.CRITIC.value,
    ]
    if final == IdeaStage.VENTURE_READY.value:
        return order
    if final in order:
        return order[: order.index(final) + 1]
    return order


async def seed_one(owner: User, spec: dict, reviewer_id: uuid.UUID) -> None:
    stages = _pipeline_stages_up_to(spec["stage"])
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            idea = Idea(
                owner_id=owner.id,
                title=spec["title"],
                description=spec["description"],
                current_stage=spec["stage"],
                is_example=True,
            )
            session.add(idea)
            await session.flush()

            for stage in stages:
                sr = StageRun(
                    idea_id=idea.id,
                    stage=stage,
                    run_number=1,
                    status=StageRunStatus.APPROVED.value
                    if stage != stages[-1] or spec["stage"] == IdeaStage.VENTURE_READY.value
                    else StageRunStatus.RUNNING.value,
                    agent_output=_fake_output(stage, spec),
                    completed_at=datetime.now(timezone.utc),
                )
                if (
                    stage == stages[-1]
                    and spec["stage"] != IdeaStage.VENTURE_READY.value
                ):
                    sr.status = StageRunStatus.RUNNING.value
                session.add(sr)
                await session.flush()

                session.add(
                    LlmCall(
                        stage_run_id=sr.id,
                        provider="mock",
                        model="demo-snapshot",
                        tokens_in=120,
                        tokens_out=80,
                        cost_eur=0,
                        latency_ms=40 + 10 * stages.index(stage),
                        status=LlmCallStatus.SUCCESS.value,
                        finish_reason="stop",
                    )
                )

                if sr.status == StageRunStatus.APPROVED.value:
                    session.add(
                        Approval(
                            stage_run_id=sr.id,
                            idea_id=idea.id,
                            decided_by=reviewer_id,
                            decision=ApprovalDecision.APPROVED.value,
                            comment="Seeded example approval",
                        )
                    )

                await session.execute(
                    text(
                        """
                        INSERT INTO audit_logs
                            (actor_user_id, event_type, idea_id, stage_run_id, meta)
                        VALUES
                            (:actor, 'stage_completed', :idea, :sr, CAST(:meta AS jsonb))
                        """
                    ),
                    {
                        "actor": str(reviewer_id),
                        "idea": str(idea.id),
                        "sr": str(sr.id),
                        "meta": '{"seeded": true}',
                    },
                )

            # Evidence samples
            session.add(
                EvidenceClaim(
                    idea_id=idea.id,
                    stage=IdeaStage.MARKET_ANALYSIS.value,
                    claim=f"[1] Market context for {spec['title'][:40]}",
                    source_url="https://example.com/market-report",
                    confidence=0.7,
                )
            )
            session.add(
                EvidenceClaim(
                    idea_id=idea.id,
                    stage=IdeaStage.MARKET_ANALYSIS.value,
                    claim=f"assumption: {spec['market_size']}",
                    source_url=None,
                    confidence=0.35,
                )
            )

            print(f"seeded example: {spec['title'][:50]} → {spec['stage']}")


def _fake_output(stage: str, spec: dict) -> dict:
    if stage == IdeaStage.INTAKE.value:
        return {
            "intake_result": {
                "is_complete": True,
                "clarifying_questions": [],
                "missing_aspects": [],
                "readiness_notes": "Seeded complete intake",
                "recommendation": "ready",
            }
        }
    if stage == IdeaStage.EVALUATION.value:
        return {
            "evaluation": {
                "score": 7,
                "summary": f"Seeded evaluation for {spec['title']}",
                "strengths": ["Clear buyer", "Measurable pain"],
                "weaknesses": ["Needs pilot evidence"],
                "recommendation": "proceed",
                "feasibility": {"score": 7, "reason": "Seeded"},
                "innovation": {"score": 6, "reason": "Seeded"},
                "risk": {"score": 5, "reason": "Seeded"},
            }
        }
    if stage == IdeaStage.MARKET_ANALYSIS.value:
        return {
            "market_analysis": {
                "market_size": spec["market_size"],
                "top_competitors": [
                    {
                        "name": "IncumbentCo",
                        "description": "Seeded competitor",
                        "threat": "medium",
                    }
                ],
                "opportunity_score": 6,
                "key_insights": [
                    "assumption: DACH mid-market underserved",
                    "OCR accuracy improving [1]",
                ],
                "recommendation": "invest"
                if "invest" in spec["recommendation_path"]
                else "monitor",
                "search_queries": ["seeded query"],
                "sources": [
                    {
                        "title": "Example market report",
                        "url": "https://example.com/market-report",
                        "snippet": "Seeded snippet",
                    }
                ],
            }
        }
    if stage == IdeaStage.BUSINESS_CASE.value:
        return {
            "business_case": {
                "price_per_month": 49,
                "price_source": "owner",
                "viability_score": 6,
                "recommendation": "go",
                "finance": {
                    "break_even_months": 18,
                    "break_even_label": "18 months",
                    "revenue_yr1_eur": 12000,
                },
                "risk_factors": ["Adoption risk"],
                "key_assumptions": ["Pilot customers in 6 months"],
            }
        }
    return {
        "critique": {
            "overall_risk": "medium",
            "weaknesses": ["Thin external evidence"],
            "contradictions": [],
            "missing_info": ["Pilot LOI"],
            "confidence_in_pipeline": 6,
            "recommendation": "revise"
            if "revise" in spec["recommendation_path"]
            else "advance",
        }
    }


async def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    owner = await upsert_example_owner()
    # Prefer existing demo reviewer; else create
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            rev = (
                await session.execute(
                    select(User).where(User.email == "reviewer@demo.local")
                )
            ).scalar_one_or_none()
            if rev is None:
                rev = User(
                    email="reviewer@demo.local",
                    hashed_password=hash_password(PASSWORD),
                    full_name="Demo Reviewer",
                    role=UserRole.REVIEWER.value,
                )
                session.add(rev)
                await session.flush()
            reviewer_id = rev.id

    await _clear_old_examples(owner.id)
    for spec in EXAMPLES:
        await seed_one(owner, spec, reviewer_id)

    await migrations_engine.dispose()
    print("done — examples are is_example=true (readable by any authenticated user)")


if __name__ == "__main__":
    asyncio.run(main())
