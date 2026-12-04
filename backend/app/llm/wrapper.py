"""
LLM Wrapper — Provider Fallback + Structured Output + Logging
==============================================================

Priority #4 (Operations):
    - Per-provider timeouts (Groq short, Ollama long)
    - Fallback: providers in LLM_PROVIDERS order (real mode only)
    - Mock ONLY when LLM_MODE=mock (explicit) — never as silent fallback
    - Logging: every attempt can be persisted via LLMCallLog (incl. finish_reason)
    - Groq: prefer json_mode/json_schema; raise max_tokens for long schemas
    - One parse/validation retry per provider with the exact ValidationError
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Type, TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.llm.pricing import estimate_cost_eur, extract_token_usage
from app.llm.structured_repair import (
    is_structured_parse_error,
    normalize_tool_call_name,
    repair_tool_call_names,
)

T = TypeVar("T", bound=BaseModel)


@dataclass
class LLMCallLog:
    provider: str
    model: str
    latency_ms: int
    status: str  # success | timeout | provider_error | fallback_used
    tokens_in: int = 0
    tokens_out: int = 0
    cost_eur: float = 0.0
    error_message: str | None = None
    finish_reason: str | None = None


class StructuredOutputError(ValueError):
    """Parse/validation failure with raw text + finish_reason for ops logs."""

    def __init__(
        self,
        message: str,
        *,
        raw_text: str | None = None,
        finish_reason: str | None = None,
        validation_error: str | None = None,
    ):
        super().__init__(message)
        self.raw_text = raw_text
        self.finish_reason = finish_reason
        self.validation_error = validation_error


class LLMAllProvidersFailed(Exception):
    def __init__(self, errors: list[str], attempt_logs: list[LLMCallLog] | None = None):
        self.errors = errors
        self.attempt_logs = attempt_logs or []
        super().__init__(f"All LLM providers failed: {'; '.join(errors)}")

    def user_message(self) -> str:
        """Short per-provider reasons for the UI; full detail stays in logs/DB."""
        if not self.attempt_logs:
            return "All LLM providers failed (details in server logs)"
        lines = ["All LLM providers failed:"]
        for log in self.attempt_logs:
            lines.append(
                f"• {log.provider}: "
                f"{brief_provider_reason(log.status, log.error_message, log.finish_reason, log.latency_ms)}"
            )
        return "\n".join(lines)


def brief_provider_reason(
    status: str,
    error_message: str | None,
    finish_reason: str | None = None,
    latency_ms: int = 0,
) -> str:
    """Safe one-line reason for the UI. Never echoes provider text (it can carry
    org IDs, keys or prompts); full detail stays in llm_calls / server logs."""
    if status == "timeout":
        return f"timed out ({latency_ms}ms)"
    err = (error_message or "").lower()
    if (finish_reason or "").lower() == "length" or "truncated" in err or "finish_reason=length" in err:
        return "response truncated (hit max tokens)"
    if "invalid_api_key" in err or re.search(r"\b(401|403)\b", err):
        return "authentication failed (check API key)"
    if "rate_limit" in err or "rate limit" in err or re.search(r"\b429\b", err):
        return "rate limited"
    if "json_validate_failed" in err or "failed to validate json" in err:
        return "returned invalid JSON"
    if "validation" in err or "failed to parse" in err or "missing" in err:
        return "output did not match schema"
    if "repeat limit" in err:
        return "generation aborted (repetition)"
    if "connect" in err or "unreachable" in err:
        return "unreachable"
    if re.search(r"\b50[234]\b", err) or "overloaded" in err or "high demand" in err:
        return "provider temporarily unavailable"
    code = re.search(r"(?:error code|status code)\D{0,3}(\d{3})", err)
    if code:
        return f"HTTP {code.group(1)} error"
    return "error (details in server logs)" if error_message else status


def llm_mode() -> str:
    mode = (get_settings().llm_mode or "real").strip().lower()
    return "mock" if mode == "mock" else "real"


def configured_provider_chain() -> list[str]:
    """Names that would be attempted in real mode (for startup log)."""
    return [name for name, _, _ in _get_providers()]


def provider_timeout_secs(provider_name: str) -> int:
    s = get_settings()
    mapping = {
        "groq": s.llm_timeout_groq,
        "gemini": s.llm_timeout_gemini,
        "openrouter": s.llm_timeout_openrouter,
        "cloudflare": s.llm_timeout_cloudflare,
        "ollama": s.llm_timeout_ollama,
    }
    return int(mapping.get(provider_name, 45))


def _structured_method_kwargs(provider_name: str, model_name: str) -> dict[str, Any]:
    """
    Avoid Groq function_calling for gpt-oss: it may return tool names as
    `functions.SchemaName` which breaks PydanticToolsParser.

    Prefer json_schema when the installed langchain-groq supports it;
    otherwise json_mode (no tool names). Ollama uses json_schema: its format=<schema>
    constrains decoding, whereas json_mode only guarantees valid JSON (llama3.2
    then renamed fields and used 'Evaluation' for the 'evaluation' literal).
    """
    if provider_name == "groq":
        import inspect

        from langchain_groq import ChatGroq

        params = inspect.signature(ChatGroq.with_structured_output).parameters
        method_ann = str(params.get("method").annotation) if "method" in params else ""
        if "json_schema" in method_ann:
            return {"method": "json_schema", "strict": True}
        return {"method": "json_mode"}
    if provider_name in ("ollama", "openrouter", "cloudflare"):
        return {"method": "json_schema"}
    return {}


def _ollama_load_options(s) -> dict[str, Any]:
    """Model-load options; warm-up must use the same ones or the first call reloads the model."""
    opts: dict[str, Any] = {"num_ctx": s.ollama_num_ctx}
    if s.ollama_num_gpu is not None:
        opts["num_gpu"] = s.ollama_num_gpu
    return opts


def _build_groq(s, max_tokens: int | None):
    if not s.groq_api_key:
        return None
    from langchain_groq import ChatGroq

    model = (s.groq_model or "openai/gpt-oss-20b").strip()
    return model, ChatGroq(
        api_key=s.groq_api_key,
        model=model,
        temperature=0,
        max_retries=0,
        max_tokens=max_tokens if max_tokens is not None else s.llm_max_tokens_groq,
    )


def _build_openai_compatible(base_url: str, api_key: str, model: str, max_tokens: int | None):
    from langchain_openai import ChatOpenAI

    kwargs: dict[str, Any] = {
        "base_url": base_url, "api_key": api_key, "model": model,
        "temperature": 0, "max_retries": 0,
    }
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    return model, ChatOpenAI(**kwargs)


def _build_openrouter(s, max_tokens: int | None):
    if not s.openrouter_api_key:
        return None
    return _build_openai_compatible(
        "https://openrouter.ai/api/v1", s.openrouter_api_key, s.openrouter_model.strip(), max_tokens
    )


def _build_cloudflare(s, max_tokens: int | None):
    if not (s.cloudflare_account_id and s.cloudflare_api_token):
        return None
    return _build_openai_compatible(
        f"https://api.cloudflare.com/client/v4/accounts/{s.cloudflare_account_id.strip()}/ai/v1",
        s.cloudflare_api_token, s.cloudflare_model.strip(), max_tokens,
    )


def _build_gemini(s, max_tokens: int | None):
    if not s.gemini_api_key:
        return None
    from langchain_google_genai import ChatGoogleGenerativeAI

    model = (s.gemini_model or "gemini-3.8-flash").strip()
    kwargs: dict[str, Any] = {
        "google_api_key": s.gemini_api_key,
        "model": model,
        "temperature": 0,
        # langchain's default 6 retries hide a 429/503 until our timeout; fail fast to the next provider
        "max_retries": 0,
    }
    if max_tokens is not None:
        kwargs["max_output_tokens"] = max_tokens
    return model, ChatGoogleGenerativeAI(**kwargs)


def _build_ollama(s, max_tokens: int | None):
    model = (s.ollama_chat_model or "").strip()
    if not model:
        return None
    from langchain_ollama import ChatOllama

    return model, ChatOllama(
        base_url=s.ollama_base_url,
        model=model,
        temperature=0,
        num_predict=max_tokens if max_tokens is not None else s.llm_max_tokens_ollama,
        **_ollama_load_options(s),
    )


_PROVIDER_BUILDERS = {
    "groq": _build_groq,
    "openrouter": _build_openrouter,
    "cloudflare": _build_cloudflare,
    "gemini": _build_gemini,
    "ollama": _build_ollama,
}


def provider_order() -> list[str]:
    """LLM_PROVIDERS as a list: known names only, first occurrence wins."""
    names: list[str] = []
    for raw in (get_settings().llm_providers or "").split(","):
        name = raw.strip().lower()
        if not name or name in names:
            continue
        if name not in _PROVIDER_BUILDERS:
            print(f"⚠️  LLM_PROVIDERS: unknown provider {name!r} ignored (known: {', '.join(_PROVIDER_BUILDERS)})")
            continue
        names.append(name)
    return names


def _get_providers(*, max_tokens: int | None = None) -> list[tuple[str, BaseChatModel, str]]:
    """Live provider chain in LLM_PROVIDERS order; providers without credentials are skipped."""
    s = get_settings()
    providers: list[tuple[str, BaseChatModel, str]] = []
    for name in provider_order():
        try:
            built = _PROVIDER_BUILDERS[name](s, max_tokens)
        except ImportError:
            continue
        if built:
            model, llm = built
            providers.append((name, llm, model))
    return providers


def _raw_message_text(raw: Any) -> str | None:
    if raw is None:
        return None
    content = getattr(raw, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
        return "".join(parts) or None
    return None


def _extract_finish_reason(raw: Any) -> str | None:
    if raw is None:
        return None
    meta = getattr(raw, "response_metadata", None) or {}
    if isinstance(meta, dict):
        for key in ("finish_reason", "stop_reason", "done_reason"):
            val = meta.get(key)
            if val:
                return str(val)
    additional = getattr(raw, "additional_kwargs", None) or {}
    if isinstance(additional, dict) and additional.get("finish_reason"):
        return str(additional["finish_reason"])
    return None


def _schema_field_hint(output_schema: Type[BaseModel]) -> str:
    fields = list(output_schema.model_fields.keys())
    return ", ".join(fields)


def _validate_dict_or_raise(
    data: Any,
    output_schema: Type[T],
    *,
    raw_text: str | None,
    finish_reason: str | None,
) -> T:
    try:
        return output_schema.model_validate(data)
    except ValidationError as ve:
        truncated = (
            finish_reason == "length"
            or (raw_text is not None and not str(raw_text).rstrip().endswith("}"))
        )
        detail = ve.errors(include_url=False)
        raise StructuredOutputError(
            f"Failed to parse {output_schema.__name__}: {ve.error_count()} validation error(s)"
            + ("; finish_reason=length (truncated?)" if truncated else ""),
            raw_text=raw_text,
            finish_reason=finish_reason or ("length" if truncated else None),
            validation_error=json.dumps(detail, default=str)[:2000],
        ) from ve


def _parse_structured_payload(
    payload: Any,
    output_schema: Type[T],
) -> tuple[T, int, int, str | None]:
    """
    Unpack include_raw payload; repair functions.* tool names; validate schema.
    Returns (parsed_model, tokens_in, tokens_out, finish_reason).
    """
    if not isinstance(payload, dict):
        if isinstance(payload, output_schema):
            return payload, 0, 0, None
        model = output_schema.model_validate(payload)
        return model, 0, 0, None

    raw = payload.get("raw")
    parsed = payload.get("parsed")
    parsing_error = payload.get("parsing_error")
    finish_reason = _extract_finish_reason(raw)
    raw_text = _raw_message_text(raw)
    tokens_in, tokens_out = extract_token_usage(raw)

    if parsed is not None:
        if isinstance(parsed, output_schema):
            return parsed, tokens_in, tokens_out, finish_reason
        model = _validate_dict_or_raise(
            parsed if not isinstance(parsed, BaseModel) else parsed.model_dump(),
            output_schema,
            raw_text=raw_text or str(parsed)[:4000],
            finish_reason=finish_reason,
        )
        return model, tokens_in, tokens_out, finish_reason

    # Parser failed — often Unknown tool type: 'functions.X'
    if raw is not None:
        repaired = repair_tool_call_names(raw)
        tool_calls = getattr(repaired, "tool_calls", None) or []
        for tc in tool_calls:
            args = tc.get("args") if isinstance(tc, dict) else getattr(tc, "args", None)
            name = tc.get("name") if isinstance(tc, dict) else getattr(tc, "name", "")
            if args is not None and normalize_tool_call_name(str(name or "")) == output_schema.__name__:
                model = _validate_dict_or_raise(
                    args,
                    output_schema,
                    raw_text=raw_text or json.dumps(args, default=str)[:4000],
                    finish_reason=finish_reason,
                )
                return model, tokens_in, tokens_out, finish_reason

        additional = getattr(repaired, "additional_kwargs", None) or {}
        for tc in additional.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            fname = normalize_tool_call_name(str(fn.get("name") or tc.get("name") or ""))
            if fname != output_schema.__name__:
                continue
            raw_args = fn.get("arguments") or "{}"
            data = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            model = _validate_dict_or_raise(
                data,
                output_schema,
                raw_text=raw_text or (raw_args if isinstance(raw_args, str) else None),
                finish_reason=finish_reason,
            )
            return model, tokens_in, tokens_out, finish_reason

        # json_mode: content is a JSON string (possibly truncated / wrong keys)
        if raw_text:
            try:
                data = json.loads(raw_text)
            except json.JSONDecodeError as je:
                truncated = finish_reason == "length" or not raw_text.rstrip().endswith("}")
                raise StructuredOutputError(
                    f"Failed to parse {output_schema.__name__} from completion "
                    f"(JSON decode: {je.msg})"
                    + ("; finish_reason=length (truncated)" if truncated else ""),
                    raw_text=raw_text[:4000],
                    finish_reason=finish_reason or ("length" if truncated else None),
                    validation_error=str(je),
                ) from je
            model = _validate_dict_or_raise(
                data,
                output_schema,
                raw_text=raw_text[:4000],
                finish_reason=finish_reason,
            )
            return model, tokens_in, tokens_out, finish_reason

    err = parsing_error or "structured output parse failed"
    raise StructuredOutputError(
        f"Failed to parse {output_schema.__name__} from completion {str(err)[:300]}",
        raw_text=raw_text[:4000] if raw_text else None,
        finish_reason=finish_reason,
        validation_error=str(err)[:2000],
    )


async def _ainvoke_structured(
    llm: BaseChatModel,
    provider_name: str,
    model_name: str,
    messages: list,
    output_schema: Type[T],
    timeout_secs: int,
) -> tuple[T, int, int, str | None]:
    method_kwargs = _structured_method_kwargs(provider_name, model_name)
    try:
        structured_llm = llm.with_structured_output(
            output_schema,
            include_raw=True,
            **method_kwargs,
        )
    except TypeError:
        method_kwargs.pop("strict", None)
        if method_kwargs.get("method") == "json_schema":
            method_kwargs["method"] = "json_mode"
        structured_llm = llm.with_structured_output(
            output_schema,
            include_raw=True,
            **method_kwargs,
        )
    payload = await asyncio.wait_for(
        structured_llm.ainvoke(messages),
        timeout=timeout_secs,
    )
    return _parse_structured_payload(payload, output_schema)


# Longer waits (e.g. daily quota) go to the next provider instead of blocking the request
MAX_RATE_LIMIT_WAIT_SECS = 20.0


def _rate_limit_wait_secs(exc: BaseException) -> float | None:
    """Seconds a 429 asks us to wait (retry-after header, else 'try again in 3.42s'); None if not a 429."""
    if getattr(exc, "status_code", None) != 429:
        return None
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    try:
        return float(headers.get("retry-after"))
    except (TypeError, ValueError):
        pass
    m = re.search(r"try again in (\d+(?:\.\d+)?)(ms|s)\b", str(exc))
    if not m:
        return None
    return float(m.group(1)) / (1000 if m.group(2) == "ms" else 1)


def _correction_hint(exc: BaseException, output_schema: Type[BaseModel]) -> str:
    fields = _schema_field_hint(output_schema)
    parts = [
        f"Your previous structured output failed validation for {output_schema.__name__}.",
        f"Required top-level fields exactly: {fields}.",
        "Do not rename fields (e.g. use market_size not market_size_estimate).",
        "Keep string values short so the JSON is complete (no truncation).",
        "Do not prefix tool/function names with 'functions.'.",
        "Return valid JSON only.",
    ]
    if isinstance(exc, StructuredOutputError):
        if exc.validation_error:
            parts.append(f"Validation detail: {exc.validation_error[:800]}")
        if exc.finish_reason:
            parts.append(f"finish_reason={exc.finish_reason}")
        if exc.raw_text:
            parts.append(f"Previous raw (truncated): {exc.raw_text[:600]}")
    else:
        parts.append(f"{type(exc).__name__}: {str(exc)[:500]}")
    return "\n".join(parts)


def _log_structured_failure(provider_name: str, exc: BaseException) -> None:
    if isinstance(exc, StructuredOutputError):
        print(
            f"❌ LLM [{provider_name}] structured failure "
            f"finish_reason={exc.finish_reason!r}\n"
            f"   validation={exc.validation_error!r}\n"
            f"   raw={exc.raw_text!r}"
        )
    else:
        print(f"❌ LLM [{provider_name}] failed: {type(exc).__name__}: {str(exc)[:200]}")


async def call_llm_structured(
    system_prompt: str,
    user_prompt: str,
    output_schema: Type[T],
    timeout_secs: int = 30,
    *,
    mock_title: str = "idea",
    max_tokens: int | None = None,
) -> tuple[T, LLMCallLog]:
    """
    Structured LLM call.
    - LLM_MODE=mock → call_llm_mock only (explicit)
    - LLM_MODE=real → providers in LLM_PROVIDERS order; on total failure raise
      LLMAllProvidersFailed (no silent mock).
    - Per provider: timeouts from settings; one parse/validation retry
      with the exact ValidationError in the correction message.
    """
    mode = llm_mode()
    if mode == "mock":
        return await call_llm_mock(output_schema=output_schema, title=mock_title)

    messages: list = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]

    providers = _get_providers(max_tokens=max_tokens)
    if not providers:
        raise LLMAllProvidersFailed(
            [
                f"no providers configured (LLM_PROVIDERS={get_settings().llm_providers!r}; set the keys for at least one); "
                f"llm_mode={mode} (refusing silent mock)"
            ],
            attempt_logs=[],
        )

    errors: list[str] = []
    attempt_logs: list[LLMCallLog] = []

    for i, (provider_name, llm, model_name) in enumerate(providers):
        is_fallback = i > 0
        # Per-provider timeouts from settings (ollama ≫ groq). timeout_secs kept for API compat.
        timeout = provider_timeout_secs(provider_name)
        _ = timeout_secs  # agents still pass it; provider settings win

        t0 = time.monotonic()
        try:
            result, tokens_in, tokens_out, finish_reason = await _ainvoke_structured(
                llm, provider_name, model_name, messages, output_schema, timeout
            )
            latency = int((time.monotonic() - t0) * 1000)
            cost_eur = estimate_cost_eur(model_name, tokens_in, tokens_out)
            print(
                f"✅ LLM [{provider_name}/{model_name}] {latency}ms "
                f"in={tokens_in} out={tokens_out} ~€{cost_eur} "
                f"finish_reason={finish_reason!r} "
                f"{'(fallback)' if is_fallback else ''}"
            )
            return result, LLMCallLog(
                provider=provider_name,
                model=model_name,
                latency_ms=latency,
                status="fallback_used" if is_fallback else "success",
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                cost_eur=cost_eur,
                finish_reason=finish_reason,
            )
        except asyncio.TimeoutError:
            latency = int((time.monotonic() - t0) * 1000)
            msg = f"{provider_name}: timeout after {timeout}s"
            errors.append(msg)
            attempt_logs.append(
                LLMCallLog(
                    provider=provider_name,
                    model=model_name,
                    latency_ms=latency,
                    status="timeout",
                    error_message=msg,
                )
            )
            print(f"⏱️  LLM [{provider_name}] timed out after {latency}ms (limit={timeout}s)")
            continue
        except Exception as exc:
            wait = _rate_limit_wait_secs(exc)
            if wait is not None and wait <= MAX_RATE_LIMIT_WAIT_SECS:
                print(f"⏳ LLM [{provider_name}] 429 — waiting {wait:.1f}s then retrying once")
                await asyncio.sleep(wait + 0.5)
                try:
                    result, tokens_in, tokens_out, finish_reason = await _ainvoke_structured(
                        llm, provider_name, model_name, messages, output_schema, timeout
                    )
                    latency = int((time.monotonic() - t0) * 1000)
                    cost_eur = estimate_cost_eur(model_name, tokens_in, tokens_out)
                    print(f"✅ LLM [{provider_name}/{model_name}] ok after 429 wait {latency}ms")
                    return result, LLMCallLog(
                        provider=provider_name,
                        model=model_name,
                        latency_ms=latency,
                        status="fallback_used" if is_fallback else "success",
                        tokens_in=tokens_in,
                        tokens_out=tokens_out,
                        cost_eur=cost_eur,
                        finish_reason=finish_reason,
                    )
                except asyncio.TimeoutError:
                    exc = TimeoutError(f"timeout after {timeout}s (after 429 wait)")
                except Exception as retry_exc:
                    exc = retry_exc
            if is_structured_parse_error(exc) or isinstance(exc, StructuredOutputError):
                _log_structured_failure(provider_name, exc)
                hint = _correction_hint(exc, output_schema)
                print(
                    f"⚠️  LLM [{provider_name}] parse/validation error — "
                    f"retry once WITH correction hint "
                    f"({type(exc).__name__}: {str(exc)[:160]})"
                )
                print(f"   correction_hint_preview: {hint[:240].replace(chr(10), ' | ')}")
                try:
                    retry_messages = list(messages) + [HumanMessage(content=hint)]
                    result, tokens_in, tokens_out, finish_reason = await _ainvoke_structured(
                        llm,
                        provider_name,
                        model_name,
                        retry_messages,
                        output_schema,
                        timeout,
                    )
                    latency = int((time.monotonic() - t0) * 1000)
                    cost_eur = estimate_cost_eur(model_name, tokens_in, tokens_out)
                    print(
                        f"✅ LLM [{provider_name}/{model_name}] retry ok {latency}ms "
                        f"in={tokens_in} out={tokens_out} ~€{cost_eur} "
                        f"finish_reason={finish_reason!r}"
                    )
                    return result, LLMCallLog(
                        provider=provider_name,
                        model=model_name,
                        latency_ms=latency,
                        status="fallback_used" if is_fallback else "success",
                        tokens_in=tokens_in,
                        tokens_out=tokens_out,
                        cost_eur=cost_eur,
                        finish_reason=finish_reason,
                    )
                except Exception as retry_exc:
                    print(
                        f"⚠️  LLM [{provider_name}] retry STILL failed: "
                        f"{type(retry_exc).__name__}: {str(retry_exc)[:200]}"
                    )
                    _log_structured_failure(provider_name, retry_exc)
                    exc = retry_exc

            latency = int((time.monotonic() - t0) * 1000)
            finish_reason = (
                exc.finish_reason if isinstance(exc, StructuredOutputError) else None
            )
            detail = str(exc)[:400]
            if isinstance(exc, StructuredOutputError) and exc.validation_error:
                detail = f"{detail} | validation={exc.validation_error[:400]}"
            msg = f"{provider_name}: {type(exc).__name__}: {detail[:200]}"
            errors.append(msg)
            attempt_logs.append(
                LLMCallLog(
                    provider=provider_name,
                    model=model_name,
                    latency_ms=latency,
                    status="provider_error",
                    error_message=detail[:1500],
                    finish_reason=finish_reason,
                )
            )
            _log_structured_failure(provider_name, exc)

    raise LLMAllProvidersFailed(errors, attempt_logs=attempt_logs)


async def warmup_ollama() -> None:
    """Small chat ping so the first real agent call is not a cold load + timeout."""
    s = get_settings()
    model = (s.ollama_chat_model or "").strip()
    if not model:
        return
    try:
        from langchain_ollama import ChatOllama
    except ImportError:
        print("⚠️  Ollama warm-up skipped (langchain-ollama not installed)")
        return

    llm = ChatOllama(
        base_url=s.ollama_base_url, model=model, temperature=0, num_predict=8,
        **_ollama_load_options(s),
    )
    t0 = time.monotonic()
    try:
        await asyncio.wait_for(
            llm.ainvoke([HumanMessage(content='Reply with the single word "ok".')]),
            timeout=min(120, s.llm_timeout_ollama),
        )
        ms = int((time.monotonic() - t0) * 1000)
        print(f"✅ Ollama warm-up ok ({model}) in {ms}ms")
    except Exception as exc:
        ms = int((time.monotonic() - t0) * 1000)
        print(f"⚠️  Ollama warm-up failed after {ms}ms: {type(exc).__name__}: {exc}")


async def call_llm_mock(
    output_schema: Type[T],
    title: str,
    **kwargs,
) -> tuple[T, LLMCallLog]:
    """Explicit mock only — used when LLM_MODE=mock (tests / offline)."""
    schema_name = output_schema.__name__

    if "Intake" in schema_name:
        mock_data = {
            "is_complete": False,
            "clarifying_questions": [
                f"Who is the primary user for '{title[:30]}'?",
                "What success metric would you measure in 90 days?",
            ],
            "missing_aspects": [
                "Target user persona",
                "Measurable success criteria",
            ],
            "readiness_notes": (
                f"[MOCK] '{title[:40]}' needs clearer user and success metrics "
                "before formal evaluation."
            ),
            "recommendation": "needs_clarification",
        }
    elif "Critic" in schema_name:
        mock_data = {
            "overall_risk": "medium",
            "weaknesses": [
                f"[MOCK] Assumptions for '{title[:25]}' may be optimistic",
                "Limited evidence for customer acquisition cost",
                "Competitive response not fully modeled",
            ],
            "contradictions": [
                {
                    "issue": "Market opportunity looks strong while break-even is relatively long",
                    "a": {"agent": "market_analysis", "field": "opportunity_score"},
                    "b": {"agent": "business_case", "field": "break_even_label"},
                },
            ],
            "missing_info": [
                "Pilot customer letters of intent",
                "Detailed regulatory compliance cost",
            ],
            "confidence_in_pipeline": 6,
            "recommendation": "revise",
        }
    elif "Business" in schema_name:
        # Assumptions only — Python compute_finance fills totals / break-even
        mock_data = {
            "price_per_month": 49.0,
            "price_source": "assumption",
            "customers_by_month": [20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130],
            "cost_items": [
                {
                    "name": "build",
                    "amount_eur": 40000,
                    "source": "assumption",
                    "cost_type": "one_time",
                },
                {
                    "name": "ops",
                    "amount_eur": 2000,
                    "source": "assumption",
                    "cost_type": "monthly",
                },
            ],
            "risk_factors": [
                "Longer sales cycle than assumed",
                "Competitor price pressure",
                "Regulatory compliance cost overrun",
            ],
            "viability_score": 7,
            "recommendation": "go",
        }
    elif "SearchQueries" in schema_name:
        mock_data = {
            "queries": [
                "OCR invoice automation ERP Europe competitors",
                "accounts payable document capture market",
            ],
        }
    elif "Market" in schema_name:
        mock_data = {
            "market_size": f"[MOCK] ~€500M European market for '{title[:30]}'",
            "market_size_is_assumption": True,
            "top_competitors": [
                {
                    "name": "CompetitorA",
                    "description": "Market leader with 35% share",
                    "threat": "high",
                },
                {
                    "name": "CompetitorB",
                    "description": "Growing startup in this space",
                    "threat": "medium",
                },
            ],
            "opportunity_score": 7,
            "key_insights": [
                "assumption: Market growing at 15% CAGR",
                "assumption: No dominant player in enterprise segment",
                "assumption: GDPR compliance is a key differentiator in EU",
            ],
            "recommendation": "invest",
        }
    else:
        mock_data = {
            "score": 6,
            "summary": f"[MOCK] Automated evaluation for '{title[:40]}'",
            "strengths": ["Innovative approach", "Market potential"],
            "weaknesses": [
                "Needs further research",
                "Resource requirements unclear",
            ],
            "recommendation": "proceed",
            "feasibility": {
                "score": 6,
                "reason": "[MOCK] Credible pilot path assumed for demo.",
            },
            "innovation": {
                "score": 6,
                "reason": "[MOCK] Moderate novelty vs existing tools.",
            },
            "risk": {
                "score": 5,
                "reason": "[MOCK] GDPR and works-council checks still needed.",
            },
            "strategic_fit": {
                "score": 6,
                "reason": "[MOCK] Adjacent to core operations if channels exist.",
            },
        }

    mock_instance = output_schema.model_validate(mock_data)
    return mock_instance, LLMCallLog(
        provider="mock",
        model="mock-v1",
        latency_ms=0,
        status="success",
        finish_reason="stop",
    )
