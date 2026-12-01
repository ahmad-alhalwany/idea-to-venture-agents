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
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-1.5-flash"
    ollama_base_url: str = "http://localhost:11434"
    # Empty = skip Ollama chat in the fallback chain
    ollama_chat_model: str = ""
    # Per-provider timeouts (Ollama needs longer cold-start / generation)
    llm_timeout_groq: int = 30
    llm_timeout_gemini: int = 45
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
