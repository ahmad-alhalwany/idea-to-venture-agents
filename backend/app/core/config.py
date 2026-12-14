"""
Pydantic Settings — قراءة كل الإعدادات من .env
=================================================
لماذا Pydantic Settings وليس os.getenv مباشرةً؟
- Type validation: DATABASE_URL لازم string، PORT لازم int
- IDE autocomplete: كل الإعدادات موثّقة في مكان واحد
- Fail-fast: لو نسيت متغيراً إلزامياً → error واضح عند الـ startup
  بدلاً من error غامض لاحقاً في الـ runtime
"""

from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    # ── Database ────────────────────────────────────────────
    # asyncpg: الـ driver الـ async لـ PostgreSQL
    # format: postgresql+asyncpg://user:pass@host:port/db
    #
    # database_url            → app_user (runtime, NOSUPERUSER / NOBYPASSRLS)
    # database_url_migrations → migrator (table owner; Alembic + DDL only)
    database_url: str
    database_url_migrations: str = ""

    # ── Redis ───────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379"

    # ── Auth / JWT ──────────────────────────────────────────
    # openssl rand -hex 32  ← لتوليد قيمة قوية
    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    # Login brute-force shield (Redis fixed window)
    login_rate_limit_ip: int = 10
    login_rate_limit_user: int = 5
    login_rate_limit_window_seconds: int = 60

    # ── App ─────────────────────────────────────────────────
    environment: str = "development"   # development | production
    debug: bool = False

    # ── LLM Providers ──
    # llm_mode: "real" (default) | "mock" (explicit only — never silent fallback)
    llm_mode: str = "real"
    # Fallback order; a provider without credentials is skipped automatically
    llm_providers: str = "groq,openrouter,cloudflare,gemini,ollama"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    # OpenRouter free models: 50 req/day without credits (1,000 after a one-time $10), 20 RPM
    openrouter_api_key: str = ""
    openrouter_model: str = "nvidia/nemotron-3.5-super-vl:free"
    # Cloudflare Workers AI free plan: 10,000 neurons/day (~49 calls/day on this model)
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    cloudflare_model: str = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    ollama_base_url: str = "http://localhost:11434"
    # Empty = skip Ollama chat in the fallback chain
    ollama_chat_model: str = ""
    # Per-provider timeouts (Ollama needs longer cold-start / generation)
    llm_timeout_groq: int = 30
    llm_timeout_gemini: int = 45
    llm_timeout_openrouter: int = 45
    llm_timeout_cloudflare: int = 45
    llm_timeout_ollama: int = 180
    # Groq completions were truncating Market JSON mid-string
    llm_max_tokens_groq: int = 4096
    # Ollama: default 4096 ctx silently truncates the Critic prompt; cap output so a bad
    # generation fails fast instead of running into llm_timeout_ollama
    ollama_num_ctx: int = 8192
    llm_max_tokens_ollama: int = 2048
    # None = Ollama decides. 0 = CPU only: partial GPU offload + JSON mode emitted
    # garbage tokens on some machines (llama3.2, Ollama 0.40)
    ollama_num_gpu: int | None = None

    # ── Langfuse (self-hosted observability) ────────────────
    # قيم فارغة → tracing معطَّل gracefully (لا يفشل الـ startup)
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "http://localhost:3100"

    # ── Public demo ─────────────────────────────────────────
    demo_runs_enabled: bool = True
    demo_guest_runs_per_day: int = 2
    demo_global_runs_per_day: int = 40
    demo_max_idea_chars: int = 4000
    demo_guest_ttl_days: int = 7
    demo_turnstile_secret_key: str = ""
    demo_turnstile_site_key: str = ""
    # Empty secret in development → Turnstile check skipped
    demo_video_url: str = (
        "https://portfolio-xi-opal-35.vercel.app/videos/idea-to-venture-demo.mp4"
    )
    demo_portfolio_url: str = "https://portfolio-xi-opal-35.vercel.app"
    demo_github_url: str = "https://github.com/ahmad-alhalwany/idea-to-venture-agents"
    demo_case_study_url: str = "https://portfolio-xi-opal-35.vercel.app"
    cors_origins: str = "http://localhost:3000"

    # ── Guardrail (eu-guardrail-slm) ─────────────────────────
    guardrail_url: str = "http://127.0.0.1:8100"
    guardrail_timeout_secs: float = 3.0
    # Local default off until guardrail-mock (or real SLM) is running
    guardrail_enabled: bool = False
    # When true and service unreachable → block (fail-closed). Demo compose sets true.
    guardrail_fail_closed: bool = True

    # ── Config: يقرأ من .env ────────────────────────────────
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",   # تجاهل المتغيرات الإضافية (POSTGRES_USER إلخ)
    )


@lru_cache
def get_settings() -> Settings:
    """
    lru_cache يضمن أن الـ .env يُقرأ مرة واحدة فقط
    طوال عمر الـ application.
    استخدم: settings = get_settings()
    """
    return Settings()


def get_migrations_database_url() -> str:
    """URL لـ Alembic / DDL — migrator. يسقط إلى database_url إن لم يُضبط."""
    s = get_settings()
    return (s.database_url_migrations or "").strip() or s.database_url
