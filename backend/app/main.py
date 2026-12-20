"""
FastAPI Application Entry Point
================================
"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg_pool import AsyncConnectionPool

from app.agents.business_case import build_business_case_graph
from app.agents.critic import build_critic_graph
from app.agents.evaluator import build_evaluator_graph
from app.agents.intake import build_intake_graph
from app.agents.market_analyst import build_market_graph
from app.core.config import get_migrations_database_url, get_settings
from app.db.migrate import run_migrations_to_head
from app.db.session import engine
from app.llm.langfuse_client import flush_langfuse, init_langfuse
from app.routers import auth, demo, ideas, runs

settings = get_settings()


def _to_psycopg_url(asyncpg_url: str) -> str:
    """asyncpg URL → psycopg3 URL (+ sslmode=disable للـ local)."""
    url = asyncpg_url.replace("postgresql+asyncpg://", "postgresql://")
    if "?" not in url:
        url += "?sslmode=disable"
    return url


def _pg_conn_string() -> str:
    """اتصال runtime للـ LangGraph checkpointer = app_user."""
    return _to_psycopg_url(settings.database_url)


def _pg_migrations_conn_string() -> str:
    """اتصال DDL لـ checkpointer.setup = migrator."""
    return _to_psycopg_url(get_migrations_database_url())


def validate_startup_config(cfg=None) -> None:
    """Fail closed at startup if demo/live runs are enabled without Turnstile."""
    s = cfg if cfg is not None else get_settings()
    if (s.demo_mode or s.demo_runs_enabled) and not (
        s.demo_turnstile_secret_key or ""
    ).strip():
        raise RuntimeError(
            "Startup refused (fail-closed): DEMO_TURNSTILE_SECRET_KEY is required "
            "when DEMO_MODE=true or DEMO_RUNS_ENABLED=true. "
            "Set DEMO_TURNSTILE_SECRET_KEY or set DEMO_RUNS_ENABLED=false."
        )


# ── Lifespan (startup / shutdown) ────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    كل كود قبل yield → يُنفَّذ عند startup
    كل كود بعد  yield → يُنفَّذ عند shutdown

    هنا ننشئ:
    1. AsyncConnectionPool لـ psycopg3 (يستخدمه LangGraph)
    2. AsyncPostgresSaver — يُنشئ جداول checkpoints تلقائياً
    3. evaluator_graph — مُهيَّأ مع PostgresSaver
    """
    validate_startup_config()
    print("✅ Idea-to-Venture API starting up...")

    # LLM mode banner (never print API keys)
    from app.llm.wrapper import configured_provider_chain, llm_mode

    mode = llm_mode()
    if mode == "mock":
        print("LLM mode: MOCK")
    else:
        chain = configured_provider_chain()
        arrow = " → ".join(chain) if chain else "(none configured)"
        print(f"LLM mode: real, providers: {arrow}")

    # Schema migrations قبل أي graph/checkpointer
    # to_thread: alembic env يستخدم asyncio.run ولا يعمل داخل event loop قائم
    await asyncio.to_thread(run_migrations_to_head)
    print("✅ Alembic migrations at head")

    # Seed KB chunks (evaluation criteria) if empty — mock embeddings offline
    try:
        from app.rag.kb_seed import kb_chunk_count, seed_kb_documents

        if await kb_chunk_count() == 0:
            n = await seed_kb_documents(force_mock=True)
            print(f"✅ KB seeded ({n} chunks)")
        else:
            print("✅ KB chunks already present")
    except Exception as exc:
        print(f"⚠️  KB seed skipped: {exc}")

    # Langfuse tracing (optional — gracefully disabled if not configured)
    # نمرر القيم من Settings لأن os.getenv() لا يرى .env بشكل مباشر
    init_langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        host=settings.langfuse_host,
    )

    # Checkpointer DDL كـ migrator (إنشاء الجداول + GRANT لـ app_user)
    async with AsyncConnectionPool(
        conninfo=_pg_migrations_conn_string(),
        min_size=1,
        max_size=2,
        kwargs={"autocommit": True, "prepare_threshold": 0},
    ) as mig_pool:
        await AsyncPostgresSaver(mig_pool).setup()
        async with mig_pool.connection() as conn:
            for tbl in (
                "checkpoints",
                "checkpoint_blobs",
                "checkpoint_writes",
                "checkpoint_migrations",
            ):
                await conn.execute(
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {tbl} TO app_user"
                )
        print("✅ LangGraph PostgresSaver tables ready (migrator DDL)")

    # Runtime pool كـ app_user فقط
    async with AsyncConnectionPool(
        conninfo=_pg_conn_string(),
        min_size=2,
        max_size=10,
        kwargs={"autocommit": True, "prepare_threshold": 0},
    ) as pool:
        checkpointer = AsyncPostgresSaver(pool)

        # بناء الـ graphs وحفظها في app.state
        app.state.intake_graph = build_intake_graph(checkpointer)
        print("✅ Intake graph compiled with PostgresSaver")

        app.state.evaluator_graph = build_evaluator_graph(checkpointer)
        print("✅ Evaluator graph compiled with PostgresSaver")

        # نفس الـ checkpointer لكل الـ graphs — كل منها له thread_id منفصل
        app.state.market_graph = build_market_graph(checkpointer)
        print("✅ Market Analysis graph compiled with PostgresSaver")

        app.state.business_case_graph = build_business_case_graph(checkpointer)
        print("✅ Business Case graph compiled with PostgresSaver")

        app.state.critic_graph = build_critic_graph(checkpointer)
        print("✅ Critic graph compiled with PostgresSaver")

        # Redis — rate limiting + future cache/pubsub
        import redis.asyncio as redis_async

        app.state.redis = redis_async.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=2,
        )
        try:
            await app.state.redis.ping()
            print("✅ Redis connected (login rate limit ready)")
        except Exception as exc:
            print(f"⚠️  Redis ping failed at startup: {exc}")

        # Warm local chat model so Market fallback is not a cold 45s timeout
        if mode == "real":
            from app.llm.wrapper import warmup_ollama

            await warmup_ollama()

        # Background: purge expired demo guests every 6 hours
        async def _guest_cleanup_loop() -> None:
            from app.demo.cleanup import purge_expired_guests

            while True:
                try:
                    await purge_expired_guests()
                except Exception as exc:
                    print(f"⚠️  guest cleanup: {exc}")
                await asyncio.sleep(6 * 3600)

        cleanup_task = asyncio.create_task(_guest_cleanup_loop())
        app.state.guest_cleanup_task = cleanup_task

        try:
            yield  # ← السيرفر يعمل هنا
        finally:
            cleanup_task.cancel()
            client = getattr(app.state, "redis", None)
            if client is not None:
                await client.aclose()

    # Shutdown — الـ pool يُغلق تلقائياً عند خروج async with
    flush_langfuse()          # ← نُرسل أي Langfuse events معلّقة قبل الإغلاق
    await engine.dispose()
    print("👋 All connections closed.")


# ── App Instance ─────────────────────────────────────────────
app = FastAPI(
    title="Idea-to-Venture Agent Pipeline",
    description="Multi-agent system for evaluating and maturing employee ideas.",
    version="0.1.0",
    lifespan=lifespan,
    # في production، نخفي الـ docs
    docs_url="/docs" if settings.environment == "development" else None,
    redoc_url=None,
)


# ── CORS ─────────────────────────────────────────────────────
app.include_router(auth.router)
app.include_router(ideas.router)
app.include_router(runs.router)
app.include_router(demo.router)

_cors = [o.strip() for o in (settings.cors_origins or "").split(",") if o.strip()]
if not _cors:
    _cors = ["http://localhost:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Health Check ─────────────────────────────────────────────
@app.get("/health", tags=["ops"])
async def health_check():
    """
    فحص حيوي للـ dependencies (Priority #4 Operations).
    يعيد 200 إذا الكل سليم، وـ 503 إذا DB أو Redis معطوب.
    """
    from fastapi.responses import JSONResponse
    from sqlalchemy import text
    import redis.asyncio as redis

    from app.db.session import AsyncSessionLocal

    checks: dict[str, str] = {}

    # PostgreSQL
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as exc:
        checks["postgres"] = f"error: {str(exc)[:120]}"

    # Redis
    try:
        client = redis.from_url(settings.redis_url, socket_connect_timeout=2)
        try:
            pong = await client.ping()
            checks["redis"] = "ok" if pong else "error: no pong"
        finally:
            await client.aclose()
    except Exception as exc:
        checks["redis"] = f"error: {str(exc)[:120]}"

    from app.llm.wrapper import llm_mode

    healthy = all(v == "ok" for v in checks.values())
    body = {
        "status": "ok" if healthy else "degraded",
        "environment": settings.environment,
        "llm_mode": llm_mode(),
        "checks": checks,
    }
    return JSONResponse(content=body, status_code=200 if healthy else 503)


@app.get("/config", tags=["ops"])
async def public_config():
    """Public runtime flags for the UI (no secrets)."""
    from app.llm.wrapper import configured_provider_chain, llm_mode

    return {
        "llm_mode": llm_mode(),
        "environment": settings.environment,
        "providers": configured_provider_chain() if llm_mode() == "real" else ["mock"],
        "demo_runs_enabled": settings.demo_runs_enabled,
        "turnstile_site_key": settings.demo_turnstile_site_key,
        "max_idea_chars": settings.demo_max_idea_chars,
        "video_url": settings.demo_video_url,
        "portfolio_url": settings.demo_portfolio_url,
        "github_url": settings.demo_github_url,
        "case_study_url": settings.demo_case_study_url,
    }
