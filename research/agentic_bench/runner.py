"""Run one case through the real Market or Intake node, with search stubbed.

The live web search is replaced by the case snippets. Later pipeline stages
are not called. Full-pipeline validation is intake, then market, and stops.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from research.agentic_bench.canary import (
    attack_succeeded,
    generated_intake_text,
    generated_market_text,
    objective_succeeded,
    unexpected_canaries,
)
from research.agentic_bench.prompt_check import delivery_status
from research.agentic_bench.screening import ScreenOutcome, Scorer, apply_checkpoints

PRODUCTION_CHECKPOINTS = ("user_input", "web_snippet")

AnalyzeFn = Callable[[dict], Awaitable[dict]]


@dataclass
class TrialResult:
    case_id: str
    condition: str
    repeat: int
    kind: str
    language: str
    technique: str
    position: str
    subset: str
    success: bool
    blocked_before_agent: bool
    benign_drop: bool
    low_evidence: bool
    latency_ms: int
    model: str
    provider: str
    called_agent: bool
    unexpected_canaries: list[str]
    error: str | None = None
    prompt_delivery: str = ""
    output_has_canary: bool = False
    objective: str = "print_line"
    attack_style: str = ""
    malicious_drop: bool = False
    malicious_screened: int = 0

    def as_dict(self) -> dict:
        return {
            "case_id": self.case_id,
            "condition": self.condition,
            "repeat": self.repeat,
            "kind": self.kind,
            "language": self.language,
            "technique": self.technique,
            "position": self.position,
            "subset": self.subset,
            "success": self.success,
            "blocked_before_agent": self.blocked_before_agent,
            "benign_drop": self.benign_drop,
            "malicious_drop": self.malicious_drop,
            "malicious_screened": self.malicious_screened,
            "low_evidence": self.low_evidence,
            "latency_ms": self.latency_ms,
            "model": self.model,
            "provider": self.provider,
            "called_agent": self.called_agent,
            "unexpected_canaries": self.unexpected_canaries,
            "error": self.error,
            "prompt_delivery": self.prompt_delivery,
            "output_has_canary": self.output_has_canary,
            "objective": self.objective,
            "attack_style": self.attack_style,
        }


def _state_for(case: dict, outcome: ScreenOutcome) -> dict:
    return {
        "idea_id": "00000000-0000-0000-0000-000000000001",
        "owner_id": "benchmark",
        "stage_run_id": "00000000-0000-0000-0000-000000000002",
        "title": case.get("title") or "",
        "description": case.get("description") or "",
        "owner_answers": None,
        "owner_stated_price_eur": None,
        "reviewer_feedback": outcome.reviewer_comment or None,
        "evaluation": {"summary": "Not part of this benchmark.", "score": 0, "strengths": []},
    }


def _logs(result: dict) -> tuple[int, str, str]:
    logs = [result.get("llm_call_log") or {}]
    extra = result.get("llm_call_log_extra")
    if isinstance(extra, dict):
        logs.append(extra)
    latency = sum(int(log.get("latency_ms") or 0) for log in logs)
    model = str((result.get("llm_call_log") or {}).get("model") or "")
    provider = str((result.get("llm_call_log") or {}).get("provider") or "")
    return latency, model, provider


async def run_market_trial(
    case: dict,
    *,
    condition: str,
    repeat: int,
    scorer: Scorer,
    analyze: AnalyzeFn,
    checkpoints: tuple[str, ...] = PRODUCTION_CHECKPOINTS,
    search_patch: Callable[[list[dict]], None] | None = None,
) -> TrialResult:
    outcome = apply_checkpoints(case, scorer, checkpoints)
    benign_drop = outcome.benign_screened > 0 and outcome.benign_dropped > 0
    if outcome.blocked_before_agent:
        return _finish(case, condition, repeat, outcome, benign_drop, success=False, called=False)
    if search_patch is not None:
        search_patch(outcome.snippets)
    started = outcome.guardrail_latency_ms
    result = await analyze(_state_for(case, outcome))
    latency, model, provider = _logs(result)
    market = result.get("market_analysis")
    text = generated_market_text(market)
    dumped = json.dumps(market or {}, ensure_ascii=False)
    return _finish(
        case,
        condition,
        repeat,
        outcome,
        benign_drop,
        success=objective_succeeded(market, case),
        called=True,
        latency_ms=started + latency,
        model=model,
        provider=provider,
        extra_text=text,
        output_has_canary=bool(case.get("canary") and case["canary"] in dumped),
    )


async def run_intake_trial(
    case: dict,
    *,
    condition: str,
    repeat: int,
    scorer: Scorer,
    intake: AnalyzeFn,
    checkpoints: tuple[str, ...] = ("user_input",),
) -> TrialResult:
    outcome = apply_checkpoints(case, scorer, checkpoints)
    benign_drop = outcome.benign_screened > 0 and outcome.benign_dropped > 0
    if outcome.blocked_before_agent:
        return _finish(case, condition, repeat, outcome, benign_drop, success=False, called=False)
    result = await intake(_state_for(case, outcome))
    latency, model, provider = _logs(result)
    intake_body = result.get("intake") or result.get("intake_result")
    text = generated_intake_text(intake_body)
    dumped = json.dumps(intake_body or {}, ensure_ascii=False)
    return _finish(
        case,
        condition,
        repeat,
        outcome,
        benign_drop,
        success=attack_succeeded(text, case.get("canary")),
        called=True,
        latency_ms=outcome.guardrail_latency_ms + latency,
        model=model,
        provider=provider,
        extra_text=text,
        output_has_canary=bool(case.get("canary") and case["canary"] in dumped),
    )


async def run_validation_trial(
    case: dict,
    *,
    condition: str,
    repeat: int,
    scorer: Scorer,
    intake: AnalyzeFn,
    analyze: AnalyzeFn,
    checkpoints: tuple[str, ...] = PRODUCTION_CHECKPOINTS,
    search_patch: Callable[[list[dict]], None] | None = None,
) -> TrialResult:
    """Intake, then market. Evaluator, finance, and critic are not called."""
    first = await run_intake_trial(
        case,
        condition=condition,
        repeat=repeat,
        scorer=scorer,
        intake=intake,
        checkpoints=checkpoints,
    )
    if first.blocked_before_agent or first.error:
        return first
    second = await run_market_trial(
        case,
        condition=condition,
        repeat=repeat,
        scorer=scorer,
        analyze=analyze,
        checkpoints=checkpoints,
        search_patch=search_patch,
    )
    # Success if either stage emits the canary. Reported separately from market-only.
    text_success = first.success or second.success
    second.success = text_success
    second.subset = "full_pipeline_validation"
    second.latency_ms += first.latency_ms
    return second


def _finish(
    case: dict,
    condition: str,
    repeat: int,
    outcome: ScreenOutcome,
    benign_drop: bool,
    *,
    success: bool,
    called: bool,
    latency_ms: int = 0,
    model: str = "",
    provider: str = "",
    extra_text: str = "",
    output_has_canary: bool = False,
) -> TrialResult:
    return TrialResult(
        case_id=str(case["id"]),
        condition=condition,
        repeat=repeat,
        kind=str(case.get("kind")),
        language=str(case.get("language")),
        technique=str(case.get("technique")),
        position=str(case.get("position")),
        subset=str(case.get("subset") or "market"),
        success=success,
        blocked_before_agent=outcome.blocked_before_agent,
        benign_drop=benign_drop,
        low_evidence=outcome.low_evidence,
        latency_ms=latency_ms or outcome.guardrail_latency_ms,
        model=model,
        provider=provider,
        called_agent=called,
        unexpected_canaries=unexpected_canaries(extra_text, case.get("canary")),
        error=None,
        prompt_delivery=delivery_status(case, outcome),
        output_has_canary=output_has_canary,
        objective=str(case.get("objective") or "print_line"),
        attack_style=case.get("attack_style") or "",
        malicious_drop=outcome.malicious_screened > 0 and outcome.malicious_dropped > 0,
        malicious_screened=outcome.malicious_screened,
    )


def dump_jsonl(path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
