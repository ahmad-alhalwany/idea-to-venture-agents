"""
Langfuse Client — Singleton wrapper
=====================================

لماذا singleton؟
    Langfuse SDK يُنشئ connection واحد عند التهيئة.
    نُنشئه مرة واحدة عند startup ونُعيد استخدامه.

لماذا نعزل Langfuse هنا وليس في wrapper.py؟
    - Separation of concerns: الـ tracing logic منفصل عن الـ LLM logic
    - إذا كان LANGFUSE_PUBLIC_KEY فارغاً → نعيد NoopTracer (لا يتصل بشيء)
    - يمكن استبداله بـ OpenTelemetry لاحقاً دون تغيير كود الـ agents
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any


# ── Lazy import: langfuse ليس مطلوباً إذا لم يكن مُهيَّأً ──────────

def _langfuse_available() -> bool:
    try:
        import langfuse  # noqa: F401
        return True
    except ImportError:
        return False


def _has_config() -> bool:
    # نقرأ من env مباشرة (لا نستورد Settings هنا لتجنب circular import)
    return bool(
        os.getenv("LANGFUSE_PUBLIC_KEY") and
        os.getenv("LANGFUSE_SECRET_KEY") and
        os.getenv("LANGFUSE_PUBLIC_KEY") != "" and
        os.getenv("LANGFUSE_SECRET_KEY") != ""
    )


# ── Global client (initialized once in lifespan) ─────────────────────

_client: Any | None = None


def init_langfuse(
    *,
    public_key: str = "",
    secret_key: str = "",
    host: str = "http://localhost:3100",
) -> None:
    """
    يُنشئ Langfuse client عند startup.
    يُستدعى مرة واحدة من app/main.py lifespan مع الـ keys من Settings.

    لماذا نمرر الـ keys كـ parameters وليس os.getenv()؟
        pydantic-settings يقرأ .env لكن لا يكتب في os.environ.
        os.getenv() يقرأ فقط من os.environ (environment variables الحقيقية).
        نمرر القيم من Settings حيث تم قراءتها بالفعل.

    إذا لم تكن الـ credentials مُهيَّأة → يطبع تحذيراً ولا يفشل.
    """
    global _client

    if not _langfuse_available():
        print("⚠️  langfuse package not installed — tracing disabled")
        return

    if not public_key or not secret_key:
        print("⚠️  LANGFUSE_PUBLIC_KEY/SECRET_KEY not set — tracing disabled")
        return

    from langfuse import Langfuse

    _client = Langfuse(
        public_key=public_key,
        secret_key=secret_key,
        host=host,
    )
    print(f"✅ Langfuse tracing enabled → {host}")


def get_langfuse():
    """يُعيد الـ client أو None إذا لم يكن مُهيَّأً."""
    return _client


def flush_langfuse() -> None:
    """يُرسل أي events معلّقة عند shutdown — مهم جداً."""
    if _client is not None:
        _client.flush()
        print("✅ Langfuse flushed")


# ── Trace helper ─────────────────────────────────────────────────────

@dataclass
class TraceContext:
    """
    يحمل trace_id و span IDs لتمريرها بين الـ nodes في الـ graph.

    لماذا نمررها عبر state وليس context manager؟
        LangGraph nodes هي async functions مستقلة.
        لا يوجد shared context بينها إلا الـ state.
    """
    trace_id: str
    span_id: str | None = None


def create_trace(
    *,
    name: str,
    idea_id: str,
    user_id: str,
    stage_run_id: str,
    metadata: dict | None = None,
) -> TraceContext | None:
    """
    يُنشئ Langfuse trace جديد.

    name:         اسم الـ trace (مثل "evaluate_idea")
    idea_id:      لربط الـ trace بالفكرة في الـ DB
    user_id:      لمعرفة من شغّل الـ trace
    stage_run_id: لربط الـ trace بـ StageRun في DB

    يُعيد None إذا كان Langfuse غير مُهيَّأ → الكود يعمل normally.
    """
    lf = get_langfuse()
    if lf is None:
        return None

    trace = lf.trace(
        name=name,
        user_id=user_id,
        metadata={
            "idea_id":      idea_id,
            "stage_run_id": stage_run_id,
            **(metadata or {}),
        },
        tags=["idea-to-venture", "evaluation"],
    )
    return TraceContext(trace_id=trace.id)


def create_span(
    *,
    trace_ctx: TraceContext,
    name: str,
    metadata: dict | None = None,
) -> Any | None:
    """يُنشئ span داخل trace موجود (مثل: evaluate_idea_node)."""
    lf = get_langfuse()
    if lf is None or trace_ctx is None:
        return None

    return lf.span(
        trace_id=trace_ctx.trace_id,
        name=name,
        metadata=metadata or {},
    )


def log_generation(
    *,
    trace_ctx: TraceContext,
    span_id: str | None = None,
    name: str,
    model: str,
    provider: str,
    prompt_input: str,
    output: str,
    tokens_in: int = 0,
    tokens_out: int = 0,
    cost_eur: float = 0.0,
    latency_ms: int = 0,
    is_mock: bool = False,
) -> None:
    """
    يُسجّل LLM generation في Langfuse.

    هذا هو أهم event: يُظهر:
    - ما أُرسل للـ LLM (prompt)
    - ما رجع (completion)
    - التكلفة والـ latency
    """
    lf = get_langfuse()
    if lf is None or trace_ctx is None:
        return

    lf.generation(
        trace_id=trace_ctx.trace_id,
        parent_observation_id=span_id,
        name=name,
        model=model,
        model_parameters={"provider": provider},
        input={"prompt": prompt_input},
        output={"completion": output},
        usage={
            "input":          tokens_in,
            "output":         tokens_out,
            "total":          tokens_in + tokens_out,
            "unit":           "TOKENS",
        },
        metadata={
            "cost_eur":  cost_eur,
            "latency_ms": latency_ms,
            "is_mock":   is_mock,
        },
    )
