"""UI-facing provider errors never echo raw provider text (org IDs, keys, prompts)."""

import pytest

from app.llm.wrapper import LLMAllProvidersFailed, LLMCallLog, brief_provider_reason
from app.routers.runs import _ui_error

ORG = "org_01abcdefghijklmnop"
# Shapes seen in the QA run of 2026-12-01
GROQ_429 = (
    "Error code: 429 - {'error': {'message': 'Rate limit reached for model `openai/gpt-oss-20b` "
    f"in organization `{ORG}` service tier `on_demand` on tokens per minute (TPM): Limit 8000, "
    "Used 3996, Requested 4460. Please try again in 3.42s.', 'type': 'tokens', 'code': 'rate_limit_exceeded'}}"
)
GROQ_401 = "Error code: 401 - {'error': {'message': 'Invalid API Key', 'code': 'invalid_api_key'}}"
GROQ_JSON = ("Error code: 400 - {'error': {'message': \"Failed to validate JSON. Please adjust your prompt.\", "
             f"'failed_generation': 'secret prompt text {ORG}'}}}}")
OLLAMA_500 = "an error was encountered while running the model: read tcp 127.0.0.1:62808->127.0.0.1:49677 (status code: 500)"
OLLAMA_REPEAT = "prediction aborted, token repeat limit reached (status code: 500)"


@pytest.mark.parametrize(
    "status, msg, expected",
    [
        ("provider_error", GROQ_429, "rate limited"),
        ("provider_error", GROQ_401, "authentication failed (check API key)"),
        ("provider_error", GROQ_JSON, "returned invalid JSON"),
        ("provider_error", OLLAMA_REPEAT, "generation aborted (repetition)"),
        ("provider_error", OLLAMA_500, "HTTP 500 error"),
        # Gemini (google.api_core) phrasing, from a real run
        ("failed", "ResourceExhausted: 429 You exceeded your current quota", "rate limited"),
        ("failed", "ServiceUnavailable: 503 This model is currently experiencing high demand.",
         "provider temporarily unavailable"),
        ("provider_error", "something odd happened at 10.0.0.5", "error (details in server logs)"),
        ("timeout", "ollama: timeout after 180s", "timed out (180000ms)"),
    ],
)
def test_brief_reason_categories(status, msg, expected):
    out = brief_provider_reason(status, msg, None, 180000)
    assert out == expected
    assert ORG not in out


def test_stage_failure_message_has_no_raw_provider_text():
    exc = LLMAllProvidersFailed(
        ["groq: " + GROQ_429, "ollama: timeout"],
        attempt_logs=[
            LLMCallLog(provider="groq", model="g", latency_ms=900, status="provider_error", error_message=GROQ_429),
            LLMCallLog(provider="ollama", model="o", latency_ms=180000, status="timeout", error_message="timeout"),
        ],
    )
    msg = _ui_error(exc)
    assert msg == "All LLM providers failed:\n• groq: rate limited\n• ollama: timed out (180000ms)"
    assert ORG not in msg


def test_non_llm_exception_shows_only_type():
    msg = _ui_error(RuntimeError("password=hunter2 at db host 10.0.0.5"))
    assert msg == "Stage failed: RuntimeError (details in server logs)"
