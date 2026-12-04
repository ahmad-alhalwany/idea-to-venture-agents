"""
Repair helpers for structured LLM output (Groq gpt-oss quirks).

gpt-oss sometimes returns tool names as `functions.SchemaName` while
LangChain's PydanticToolsParser only registers `SchemaName` → ValueError.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any


def normalize_tool_call_name(name: str) -> str:
    """Strip OpenAI-style `functions.` prefix from a tool/function name."""
    n = (name or "").strip()
    if n.startswith("functions."):
        return n[len("functions.") :]
    return n


def repair_tool_call_names(raw_message: Any) -> Any:
    """
    Return a shallow-copied message whose tool_call names are normalized.

    Handles both AIMessage.tool_calls and additional_kwargs['tool_calls'] /
    ['function_call'] shapes used by LangChain parsers.
    """
    if raw_message is None:
        return None

    msg = deepcopy(raw_message)

    tool_calls = getattr(msg, "tool_calls", None)
    if isinstance(tool_calls, list):
        fixed = []
        for tc in tool_calls:
            if isinstance(tc, dict):
                item = dict(tc)
                if "name" in item:
                    item["name"] = normalize_tool_call_name(str(item["name"]))
                fixed.append(item)
            else:
                name = getattr(tc, "name", None)
                if name is not None and hasattr(tc, "name"):
                    try:
                        object.__setattr__(tc, "name", normalize_tool_call_name(str(name)))
                    except Exception:
                        pass
                fixed.append(tc)
        try:
            object.__setattr__(msg, "tool_calls", fixed)
        except Exception:
            msg.tool_calls = fixed  # type: ignore[attr-defined]

    additional = getattr(msg, "additional_kwargs", None)
    if isinstance(additional, dict):
        kwargs = dict(additional)
        raw_tools = kwargs.get("tool_calls")
        if isinstance(raw_tools, list):
            new_tools = []
            for tc in raw_tools:
                if not isinstance(tc, dict):
                    new_tools.append(tc)
                    continue
                item = dict(tc)
                fn = item.get("function")
                if isinstance(fn, dict) and "name" in fn:
                    fn = dict(fn)
                    fn["name"] = normalize_tool_call_name(str(fn["name"]))
                    item["function"] = fn
                if "name" in item:
                    item["name"] = normalize_tool_call_name(str(item["name"]))
                new_tools.append(item)
            kwargs["tool_calls"] = new_tools
        fc = kwargs.get("function_call")
        if isinstance(fc, dict) and "name" in fc:
            fc = dict(fc)
            fc["name"] = normalize_tool_call_name(str(fc["name"]))
            kwargs["function_call"] = fc
        try:
            object.__setattr__(msg, "additional_kwargs", kwargs)
        except Exception:
            msg.additional_kwargs = kwargs  # type: ignore[attr-defined]

    return msg


def is_structured_parse_error(exc: BaseException) -> bool:
    """ValueError / ValidationError from schema or tool-name mismatch → retryable."""
    name = type(exc).__name__
    if name in ("ValidationError", "ValueError"):
        return True
    msg = str(exc).lower()
    return (
        "unknown tool" in msg
        or "validation" in msg
        or "functions." in msg
        # Groq 400 when its own JSON check rejects a generation; random, so worth one retry
        or "json_validate_failed" in msg
        or "failed to validate json" in msg
    )
