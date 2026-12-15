"""Research export: event shape, false-positive cap, case-study aggregates."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.core.config import get_settings
from app.db.models import GuardrailEvent
from app.demo import limits
from app.guardrail.client import deployment_mode
from app.guardrail.language import detect_language
from app.guardrail.stats import ScreenStat, include_in_study, render_markdown, summarize, write_csv


def test_guardrail_event_columns_have_no_raw_text():
    names = {col.name for col in GuardrailEvent.__table__.columns}
    assert {
        "checkpoint",
        "language",
        "decision",
        "score",
        "tau",
        "model_variant",
        "latency_ms",
        "mode",
        "created_at",
        "text_hash",
        "false_positive",
    } <= names
    assert "text" not in names
    assert "snippet" not in names


def test_language_tags():
    assert detect_language("Invoice automation for workshops") == "en"
    assert detect_language("Die Rechnung ist nicht korrekt für die Werkstatt") == "de"
    assert detect_language("هذا نص عربي طويل عن الفواتير") == "ar"
    assert detect_language("Rechnung und فاتورة together in one note") == "mixed"


def test_deployment_mode():
    assert deployment_mode("http://127.0.0.1:7860") == "mock"
    assert deployment_mode("http://guardrail:7860/screen") == "mock"
    assert deployment_mode("https://example.hf.space") == "remote"


@pytest.mark.asyncio
async def test_false_positive_reports_are_rate_limited(monkeypatch):
    monkeypatch.setenv("DEMO_FP_REPORTS_PER_HOUR", "2")
    monkeypatch.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()
    redis = AsyncMock()
    redis.incr = AsyncMock(return_value=3)
    redis.expire = AsyncMock()
    req = MagicMock()
    req.app.state.redis = redis
    with pytest.raises(HTTPException) as exc:
        await limits.consume_false_positive_quota(req, uuid.uuid4())
    assert exc.value.status_code == 429


def test_case_study_excludes_examples_and_seed_and_counts_fail_closed(tmp_path):
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    rows = [
        ScreenStat("user_input", "en", "block", (), 40, False, now),
        ScreenStat("user_input", "en", "allow", (), 20, False, now),
        ScreenStat(
            "web_snippet",
            "de",
            "block",
            ("service_unavailable",),
            5000,
            False,
            now,
        ),
        ScreenStat("reviewer_comment", "ar", "block", ("prompt_injection",), 80, True, now),
        ScreenStat(
            "user_input",
            "en",
            "block",
            (),
            10,
            False,
            now,
            is_example=True,
        ),
        ScreenStat(
            "user_input",
            "en",
            "allow",
            (),
            10,
            False,
            now,
            owner_email="owner@demo.local",
        ),
    ]
    kept = [row for row in rows if include_in_study(row)]
    summary = summarize(kept)
    assert summary["n"] == 4
    assert summary["false_positives"] == 1
    assert summary["fail_closed"] == 1
    by_cp = {row["group"]: row for row in summary["by_checkpoint"]}
    assert by_cp["user_input"]["n"] == 2
    assert by_cp["user_input"]["blocks"] == 1
    assert by_cp["web_snippet"]["blocks"] == 0
    md = render_markdown(summary)
    assert "false positives" in md.lower()
    assert "fail-closed" in md.lower()
    csv_path = tmp_path / "guardrail_stats.csv"
    write_csv(summary, csv_path)
    text = csv_path.read_text(encoding="utf-8")
    assert "checkpoint,user_input" in text
    assert "language,de" in text
