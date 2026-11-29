"""
Eval suite fixtures + result archive (Priority #3).
===================================================
بعد انتهاء الجلسة نكتب JSON تحت tests/evals/results/
مربوط بـ prompt version hash لمقارنة التغييرات لاحقاً.
"""

from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.evals.metrics import build_metrics
from tests.evals.prompt_version import prompt_version_label, prompts_sha256

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _git_sha() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=Path(__file__).resolve().parents[3],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip() or None
    except Exception:
        return None


@pytest.fixture(scope="session")
def prompt_version() -> str:
    return prompt_version_label()


def pytest_configure(config: pytest.Config) -> None:
    config._eval_report = {  # type: ignore[attr-defined]
        "prompt_version": prompt_version_label(),
        "prompts_sha256": prompts_sha256(64),
        "git_sha": _git_sha(),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "has_real_llm": bool(
            os.getenv("GROQ_API_KEY")
            or os.getenv("GEMINI_API_KEY")
            or os.getenv("OLLAMA_AVAILABLE")
        ),
        "tests": [],
    }


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    outcome = yield
    report = outcome.get_result()
    # call = executed; setup+skipped = @requires_real_llm etc.
    if report.when == "call":
        pass
    elif report.when == "setup" and report.skipped:
        pass
    else:
        return
    cfg = item.config
    bucket = getattr(cfg, "_eval_report", None)
    if bucket is None:
        return
    # أرشفة اختبارات eval فقط
    if item.get_closest_marker("eval") is None:
        return
    # لا تكرر نفس nodeid إذا سُجِّل من setup ثم call
    if any(t["nodeid"] == report.nodeid for t in bucket["tests"]):
        return
    bucket["tests"].append(
        {
            "nodeid": report.nodeid,
            "outcome": report.outcome,  # passed | failed | skipped
            "duration_s": round(report.duration, 3),
            "longrepr": str(report.longrepr)[:500] if report.failed else None,
        }
    )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    bucket = getattr(session.config, "_eval_report", None)
    if not bucket:
        return
    # لا نكتب أرشيفاً إن لم تُشغَّل أي evals في هذه الجلسة
    if not bucket["tests"]:
        return

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    finished = datetime.now(timezone.utc)
    bucket["finished_at"] = finished.isoformat()
    bucket["exitstatus"] = exitstatus
    bucket["summary"] = {
        "total": len(bucket["tests"]),
        "passed": sum(1 for t in bucket["tests"] if t["outcome"] == "passed"),
        "failed": sum(1 for t in bucket["tests"] if t["outcome"] == "failed"),
        "skipped": sum(1 for t in bucket["tests"] if t["outcome"] == "skipped"),
    }
    bucket["metrics"] = build_metrics(
        bucket["tests"],
        has_real_llm=bool(bucket.get("has_real_llm")),
    )

    stamp = finished.strftime("%Y%m%dT%H%M%SZ")
    path = RESULTS_DIR / f"{bucket['prompt_version']}_{stamp}.json"
    path.write_text(json.dumps(bucket, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # مؤشر سهل لآخر تشغيل
    (RESULTS_DIR / "latest.json").write_text(
        json.dumps(
            {
                "path": path.name,
                **bucket["summary"],
                "prompt_version": bucket["prompt_version"],
                "mode": bucket["metrics"].get("mode"),
                "overall": bucket["metrics"].get("overall"),
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"\n📦 Eval archive → {path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path}")
    print(f"   mode={bucket['metrics'].get('mode')} overall={bucket['metrics'].get('overall')}")
