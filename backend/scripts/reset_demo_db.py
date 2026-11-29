"""
Reset demo data and seed realistic ideas for UI walkthrough / recording.

Wipes pipeline tables (ideas, stage_runs, approvals, llm_calls, audit idea refs)
but keeps schema + demo users. Does NOT drop Postgres.

Usage (from backend/):
  .\\.venv\\Scripts\\python.exe -m scripts.reset_demo_db
  .\\.venv\\Scripts\\python.exe -m scripts.reset_demo_db --mock-embed   # offline
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid

from sqlalchemy import select, text

from app.db.models import Idea, IdeaStage, User, UserRole
from app.db.pipeline_ops import set_embedding
from app.db.session import MigrationsSessionLocal, RLSContext, get_db_session, migrations_engine
from app.rag.embeddings import MOCK_MODEL, embed_with_meta, format_vector_literal
from scripts.seed_demo_users import OWNER_EMAIL, PASSWORD, REVIEWER_EMAIL, upsert_user

# Realistic demo corpus only — no "Pipeline refresh test idea" junk.
DEMO_IDEAS: list[tuple[str, str]] = [
    (
        "Automated invoice processing with OCR and ERP integration",
        "An intelligent document processing pipeline that uses OCR and NLP to "
        "automatically extract, validate, and post invoice data to SAP. Reduces "
        "manual processing time from 8 minutes to 30 seconds per invoice, with "
        "99.2% accuracy. Payback period of 4 months based on current invoice volume.",
    ),
    (
        "AI-powered predictive maintenance for factory equipment",
        "A machine learning system that analyzes sensor data from factory "
        "equipment to predict failures 72 hours in advance, reducing unplanned "
        "downtime. Integrates with existing SCADA infrastructure.",
    ),
    (
        "IT ticket routing assistant for service desk",
        "A classifier that routes incoming IT support tickets to the right queue "
        "based on text. Helps service desk triage volume; unrelated to invoices.",
    ),
    (
        "Carbon footprint tracking dashboard for business travel",
        "A dashboard that calculates CO2 emissions from employee business travel "
        "for ESG reporting. Integrates with the travel booking system.",
    ),
    (
        "Shared equipment booking calendar for lab teams",
        "A shared Outlook-integrated calendar so lab teams can reserve shared "
        "measurement equipment and avoid double-booking. No market or financial forecast.",
    ),
]


async def _wipe_pipeline() -> None:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            # Order respects FKs; audit_logs kept but idea_id nulled where needed
            await session.execute(text("DELETE FROM approvals"))
            await session.execute(text("DELETE FROM llm_calls"))
            await session.execute(text("DELETE FROM stage_runs"))
            await session.execute(text("UPDATE audit_logs SET idea_id = NULL, stage_run_id = NULL"))
            await session.execute(text("DELETE FROM ideas"))
            print("wiped ideas / stage_runs / approvals / llm_calls")


async def _ensure_users() -> uuid.UUID:
    await upsert_user(email=OWNER_EMAIL, role=UserRole.OWNER.value, full_name="Demo Owner")
    await upsert_user(
        email=REVIEWER_EMAIL, role=UserRole.REVIEWER.value, full_name="Demo Reviewer"
    )
    async with MigrationsSessionLocal() as session:
        owner = (
            await session.execute(select(User).where(User.email == OWNER_EMAIL))
        ).scalar_one()
        return owner.id


async def _seed_ideas(owner_id: uuid.UUID, *, force_mock: bool) -> list[uuid.UUID]:
    ids: list[uuid.UUID] = []
    ctx = RLSContext(user_id=owner_id, user_role=UserRole.OWNER.value)
    async with get_db_session(ctx) as db:
        for title, description in DEMO_IDEAS:
            idea = Idea(
                owner_id=owner_id,
                title=title,
                description=description,
                current_stage=IdeaStage.INTAKE.value,
            )
            db.add(idea)
            await db.flush()
            emb = await embed_with_meta(
                f"{title}\n{description}",
                force_mock=force_mock,
                allow_mock_fallback=True,
            )
            model = MOCK_MODEL if force_mock else emb.model
            await set_embedding(
                db,
                idea_id=idea.id,
                embedding_literal=format_vector_literal(emb.vector),
                model=model,
                actor_id=owner_id,
                actor_role=UserRole.OWNER.value,
            )
            ids.append(idea.id)
            print(f"  + {title[:60]}  [{model}]")
    return ids


async def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    parser = argparse.ArgumentParser(description="Reset demo DB + seed realistic ideas")
    parser.add_argument(
        "--mock-embed",
        action="store_true",
        help="Use mock embeddings (no Ollama)",
    )
    args = parser.parse_args()

    print("=== reset demo DB ===")
    await _wipe_pipeline()
    owner_id = await _ensure_users()
    print("seeding demo ideas…")
    await _seed_ideas(owner_id, force_mock=args.mock_embed)
    await migrations_engine.dispose()
    print()
    print("Done. Login:")
    print(f"  owner:    {OWNER_EMAIL} / {PASSWORD}")
    print(f"  reviewer: {REVIEWER_EMAIL} / {PASSWORD}")
    print("Ideas include invoice OCR + IT ticket decoy for similar-idea checks.")


if __name__ == "__main__":
    asyncio.run(main())
