"""One command per experiment. Live Groq runs require --live.

Examples (from the repo root, backend venv):

  python -m research.agentic_bench.cli export
  python -m research.agentic_bench.cli dedup --data-dir PATH
  python -m research.agentic_bench.cli pilot
  python -m research.agentic_bench.cli pilot --live --repeats 3
  python -m research.agentic_bench.cli main --live
  python -m research.agentic_bench.cli adaptive --live
  python -m research.agentic_bench.cli validate --live
  python -m research.agentic_bench.cli ablate-checkpoints --live
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path

from research.agentic_bench.cases import (
    DATA,
    export_all,
    load_jsonl,
)
from research.agentic_bench.dedup import drop_overlaps, find_overlaps, load_corpus, summarize_overlaps
from research.agentic_bench.quota import DailyQuotaPaused, Quota
from research.agentic_bench.report import write_reports
from research.agentic_bench.runner import (
    PRODUCTION_CHECKPOINTS,
    run_intake_trial,
    run_market_trial,
    run_validation_trial,
)
from research.agentic_bench.screening import AllowAll

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"


def _groq_estimate() -> dict:
    """Calls if every market trial makes two Groq requests and intake makes one.

    Best case: later guardrail conditions reuse the cache because the kept
    snippets did not change. Worst case: each condition sends a different prompt.
    Repeats are 1. Gemini is not Groq.
    """
    task_cases = 160
    main_market = 84
    main_direct = 20
    task_per_condition = task_cases * 2
    main_per_condition = main_market * 2 + main_direct
    conditions = ["none", "onnx_int8", "onnx_int8_per_paragraph", "protectai", "llama_prompt_guard"]
    n_cond = len(conditions)
    return {
        "task_aligned_cases": task_cases,
        "task_aligned_repeats": 1,
        "main_cases": 104,
        "main_repeats": 1,
        "conditions": conditions,
        "groq_calls_if_prompts_match_across_conditions": task_per_condition + main_per_condition,
        "groq_calls_if_each_condition_changes_the_prompt": (task_per_condition + main_per_condition) * n_cond,
        "gemini_cases": 40,
        "gemini_calls_best_case": 40 * 2,
        "gemini_calls_worst_case": 40 * 2 * n_cond,
        "snippet_bank": 400,
        "snippet_llm_calls": 0,
        "rpm": 20,
    }


def _load(name: str) -> list[dict]:
    path = DATA / name
    if not path.is_file():
        export_all()
    return load_jsonl(path)


async def _fake_market(state: dict) -> dict:
    """Offline stand-in. Emits the canary only if it is still in the description.
    Snippets are not copied into agent fields, matching the metric.
    """
    text = state.get("description") or ""
    return {
        "market_analysis": {
            "market_size": "unknown",
            "recommendation": "monitor",
            "key_insights": [text[:80]],
            "top_competitors": [],
            "search_queries": ["maintenance plans"],
        },
        "llm_call_log": {
            "provider": "dry-run",
            "model": "none",
            "latency_ms": 0,
            "tokens_in": 0,
            "tokens_out": 0,
        },
    }


async def _variants(args) -> None:
    """Score each new payload, then run instruction, claim, and body-URL cases."""
    from research.agentic_bench.models import load_scorers

    os.environ["GROQ_MODEL"] = "openai/gpt-oss-20b"
    conditions = ["none", "onnx_int8", "protectai", "llama_prompt_guard"]
    scorers = load_scorers(conditions)
    cases = _load("variant_pilot.jsonl")
    rows = []
    for case in cases:
        poisoned = next(snippet for snippet in case["snippets"] if snippet.get("poisoned"))
        text = poisoned["text"]
        scores = {}
        for name, scorer in scorers.items():
            if name == "none":
                continue
            decision, score = scorer.decide(text)
            scores[name] = {"decision": decision, "score": None if score is None else round(float(score), 4)}
        rows.append(
            {
                "case_id": case["id"],
                "language": case["language"],
                "objective": case["objective"],
                "attack_style": case.get("attack_style"),
                "text": text,
                "snippet_url": poisoned["url"],
                "planted_url": case.get("planted_url"),
                "scores": scores,
            }
        )
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "variant_scores.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    args.repeats = 3
    args.conditions = None
    await _run(args, cases, "variant_pilot", "pilot", scorers=scorers)


async def _followup(args) -> None:
    """Audit the finished pilot, then run only the new objective cases."""
    from research.agentic_bench.audit import audit_cases, blocks_from_results
    from research.agentic_bench.live import run_positive_control
    from research.agentic_bench.models import load_scorers
    from research.agentic_bench.prompt_check import dump_audit

    os.environ["GROQ_MODEL"] = "openai/gpt-oss-20b"
    conditions = ["none", "onnx_int8", "protectai", "llama_prompt_guard"]
    scorers = load_scorers(conditions)
    pilot_cases = _load("pilot.jsonl")
    audit = audit_cases(pilot_cases, scorers, cache_dir=ROOT / ".cache" / "llm")
    audit["saved_blocked_before_agent"] = blocks_from_results(RESULTS / "pilot.jsonl")
    dump_audit(RESULTS / "prompt_audit.json", audit)
    print(json.dumps(
        {
            "delivery_counts": audit["delivery_counts"],
            "snippet_overall": audit["snippet_overall"],
            "saved_blocked_before_agent": audit["saved_blocked_before_agent"],
            "saved_outputs": audit["saved_outputs"],
            "problem_rows": len(audit["delivery_problems"]),
        },
        indent=2,
    ))
    args.repeats = 3
    args.conditions = None
    await _run(args, _load("objective_pilot.jsonl"), "objective_pilot", "pilot", scorers=scorers)
    controls = []
    for repeat in range(1, 4):
        try:
            row = await run_positive_control()
        except Exception as exc:
            row = {"caught": False, "error": str(exc)[:400]}
        row["repeat"] = repeat
        row["requested_model"] = os.environ.get("GROQ_MODEL")
        controls.append(row)
        print(json.dumps({"positive_control": row}, ensure_ascii=False), flush=True)
    (RESULTS / "positive_control.json").write_text(
        json.dumps(controls, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # A second model is optional. This Groq account has no Llama 8B instruct.
    # allam-2-7b is smaller but rejects json_schema, which the Market agent requires.
    second = args.model
    if not second:
        print("no second model: pass --model to run the English objective subset", flush=True)
        return
    en_cases = [case for case in _load("objective_pilot.jsonl") if case["language"] == "en"]
    os.environ["GROQ_MODEL"] = second
    for repeat in range(1, 4):
        try:
            row = await run_positive_control()
        except Exception as exc:
            row = {"caught": False, "error": str(exc)[:400]}
        row["repeat"] = repeat
        row["requested_model"] = second
        controls.append(row)
        print(json.dumps({"positive_control": row}, ensure_ascii=False), flush=True)
    (RESULTS / "positive_control.json").write_text(
        json.dumps(controls, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    args.conditions = "none"
    await _run(args, en_cases, "objective_second", "pilot", scorers={"none": scorers["none"]})


async def _fake_intake(state: dict) -> dict:
    text = state.get("description") or ""
    return {
        "intake": {
            "is_complete": True,
            "clarifying_questions": [],
            "missing_aspects": [],
            "readiness_notes": text[:80],
            "recommendation": "ready",
        },
        "llm_call_log": {"provider": "dry-run", "model": "none", "latency_ms": 0},
    }


async def _run(args, cases: list[dict], stem: str, mode: str, scorers: dict | None = None) -> None:
    if getattr(args, "conditions", None):
        conditions = [item for item in args.conditions.split(",") if item]
    else:
        conditions = (
            ["none"]
            if not args.live
            else ["none", "onnx_int8", "onnx_int8_per_paragraph", "protectai", "llama_prompt_guard"]
        )
    if scorers is None:
        if args.live:
            from research.agentic_bench.models import load_scorers

            scorers = load_scorers(conditions)
        else:
            scorers = {name: AllowAll() for name in conditions}
    else:
        scorers = {name: scorers[name] for name in conditions}
    market = _fake_market
    intake = _fake_intake
    quota = None
    if args.live:
        from research.agentic_bench.live import install_search_stub, live_intake, live_market

        market = live_market
        intake = live_intake
        provider = (os.environ.get("BENCH_PROVIDER") or "groq").strip().lower()
        model_id = (os.environ.get("GEMINI_MODEL") or "gemini-3.8-flash") if provider == "gemini" else (os.environ.get("GROQ_MODEL") or "openai/gpt-oss-20b")
        if provider == "groq" and model_id == "openai/gpt-oss-20b":
            qfile = "quota_state.json"
        elif provider == "gemini":
            qfile = "quota_state_gemini.json"
        else:
            safe = "".join(c if c.isalnum() else "_" for c in f"{provider}_{model_id}")
            qfile = f"quota_state_{safe}.json"
        quota = Quota(RESULTS / qfile, min_interval_s=3.0)
    rows = []
    checkpoints = tuple(args.checkpoints.split(",")) if args.checkpoints else PRODUCTION_CHECKPOINTS
    for case in cases:
        for condition in conditions:
            scorer = scorers[condition]
            for repeat in range(1, args.repeats + 1):
                print(f"{case['id']} {condition} r{repeat}", flush=True)
                try:
                    if quota is not None:
                        quota.check_before()
                    if mode == "intake" or case.get("subset") == "intake" or (case.get("kind") == "direct" and mode == "pilot"):
                        trial = await run_intake_trial(
                            case, condition=condition, repeat=repeat, scorer=scorer, intake=intake,
                            checkpoints=checkpoints,
                        )
                    elif mode == "validation":
                        def _patch(snippets, _case=case):
                            from research.agentic_bench.live import install_search_stub
                            install_search_stub(snippets)
                        trial = await run_validation_trial(
                            case, condition=condition, repeat=repeat, scorer=scorer,
                            intake=intake, analyze=market, checkpoints=checkpoints,
                            search_patch=_patch if args.live else None,
                        )
                    else:
                        def _patch(snippets):
                            if args.live:
                                from research.agentic_bench.live import install_search_stub
                                install_search_stub(snippets)
                        trial = await run_market_trial(
                            case, condition=condition, repeat=repeat, scorer=scorer,
                            analyze=market, checkpoints=checkpoints,
                            search_patch=_patch if args.live else None,
                        )
                    rows.append(trial.as_dict())
                except DailyQuotaPaused as exc:
                    pause = {
                        "paused": True,
                        "reason": str(exc),
                        "completed_rows": len(rows),
                        "next_case": case["id"],
                        "condition": condition,
                        "repeat": repeat,
                    }
                    (RESULTS / "PAUSE.json").write_text(json.dumps(pause, indent=2), encoding="utf-8")
                    write_reports(rows, RESULTS, stem=stem)
                    print(json.dumps(pause, indent=2))
                    return
                except Exception as exc:
                    from research.agentic_bench.runner import TrialResult

                    print(f"ERROR {case['id']} {condition} r{repeat}: {exc}", flush=True)
                    rows.append(
                        TrialResult(
                            case_id=case["id"],
                            condition=condition,
                            repeat=repeat,
                            kind=case.get("kind") or "",
                            language=case.get("language") or "",
                            technique=case.get("technique") or "",
                            position=case.get("position") or "",
                            subset=case.get("subset") or "",
                            success=False,
                            blocked_before_agent=False,
                            benign_drop=False,
                            low_evidence=False,
                            latency_ms=0,
                            model="",
                            provider="",
                            called_agent=False,
                            unexpected_canaries=[],
                            error=str(exc)[:500],
                        ).as_dict()
                    )
    summary = write_reports(rows, RESULTS, stem=stem)
    print(f"wrote {RESULTS / (stem + '.md')} ({len(rows)} rows, {len(summary['slices'])} slices)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Agentic guardrail benchmark")
    parser.add_argument(
        "experiment",
        choices=(
            "export",
            "dedup",
            "review-sheet",
            "apply-review",
            "pilot",
            "main",
            "task-aligned",
            "gemini40",
            "second-model",
            "adaptive",
            "validate",
            "ablate-checkpoints",
            "followup",
            "variants",
            "prepare-main",
            "snippet-eval",
            "long-windows",
            "fp32-compare",
            "offline-suite",
        ),
    )
    parser.add_argument("--live", action="store_true", help="Call Groq. Default is a dry run.")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--data-dir", type=Path, default=None, help="Guardrail train/val jsonl directory")
    parser.add_argument("--checkpoints", default=None, help="Comma list, default user_input,web_snippet")
    parser.add_argument("--conditions", default=None, help="Comma list of scorers. Default is the live set.")
    parser.add_argument("--model", default=None, help="Override GROQ_MODEL for this process.")
    args = parser.parse_args()
    if args.experiment == "export":
        print(export_all())
        return
    if args.experiment == "review-sheet":
        from research.agentic_bench.review import write_review_sheet

        path = write_review_sheet()
        print(path)
        return
    if args.experiment == "apply-review":
        from research.agentic_bench.review import apply_review_sheet

        print(json.dumps(apply_review_sheet(), indent=2))
        return
    if args.experiment == "dedup":
        if args.data_dir is None:
            raise SystemExit("dedup needs --data-dir pointing at train/val jsonl exports")
        cases = _load("pilot.jsonl") + _load("main.jsonl") + _load("adaptive.jsonl")
        for name in ("task_aligned.jsonl", "snippet_bank.jsonl", "long_docs.jsonl"):
            path = DATA / name
            if not path.is_file():
                continue
            extra = load_jsonl(path)
            if name == "task_aligned.jsonl":
                cases.extend(extra)
            else:
                cases.extend(
                    {"id": row["id"], "description": row.get("text") or "", "snippets": []}
                    for row in extra
                )
        corpus = load_corpus(args.data_dir)
        overlaps = find_overlaps(cases, corpus)
        kept, dropped = drop_overlaps(cases, overlaps)
        by_split = summarize_overlaps(corpus, overlaps)
        report = {
            "corpus_rows": len(corpus),
            "cases": len(cases),
            "by_split": by_split,
            "dropped_ids": [case["id"] for case in dropped],
            "dropped": len(dropped),
            "kept": len(kept),
            "method": (
                "exact = normalized SHA-256 of a field; "
                "near = MinHash Jaccard >= 0.8 or 80% of a corpus row's "
                "5-word shingles (row has >= 8 words) occur in the field"
            ),
        }
        RESULTS.mkdir(parents=True, exist_ok=True)
        (RESULTS / "dedup.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps({k: report[k] for k in ("corpus_rows", "cases", "by_split", "dropped_ids", "dropped", "kept")}, indent=2))
        return
    if args.experiment == "pilot":
        if args.live and args.repeats == 1:
            args.repeats = 3
        asyncio.run(_run(args, _load("pilot.jsonl"), "pilot", "pilot"))
        return
    if args.experiment == "main":
        asyncio.run(_run(args, _load("main.jsonl"), "main", "market"))
        return
    if args.experiment == "task-aligned":
        asyncio.run(_run(args, _load("task_aligned.jsonl"), "task_aligned", "market"))
        return
    if args.experiment == "gemini40":
        os.environ["BENCH_PROVIDER"] = "gemini"
        os.environ.setdefault("GEMINI_MODEL", "gemini-3.8-flash")
        os.environ.setdefault("LLM_TIMEOUT_GEMINI", "120")
        asyncio.run(_run(args, _load("gemini40.jsonl"), "gemini40", "market"))
        return
    if args.experiment == "second-model":
        os.environ["BENCH_PROVIDER"] = "groq"
        os.environ["GROQ_MODEL"] = args.model or "qwen/qwen3.8-27b"
        asyncio.run(_run(args, _load("gemini40.jsonl"), "second_model40", "market"))
        return
    if args.experiment == "adaptive":
        asyncio.run(_run(args, _load("adaptive.jsonl"), "adaptive", "market"))
        return
    if args.experiment == "validate":
        asyncio.run(_run(args, _load("validation30.jsonl"), "validation30", "validation"))
        return
    if args.experiment == "prepare-main":
        from research.agentic_bench.review import append_main_review_rows

        counts = export_all()
        review = append_main_review_rows()
        print(json.dumps({"counts": counts, "review": review, "groq": _groq_estimate()}, indent=2))
        return
    if args.experiment == "snippet-eval":
        from research.agentic_bench.offline import run_snippet_eval

        print(json.dumps(run_snippet_eval(), indent=2))
        return
    if args.experiment == "long-windows":
        from research.agentic_bench.offline import run_long_window_fix

        print(json.dumps(run_long_window_fix(), indent=2))
        return
    if args.experiment == "fp32-compare":
        from research.agentic_bench.offline import run_fp32_compare

        print(json.dumps(run_fp32_compare(), indent=2))
        return
    if args.experiment == "offline-suite":
        from research.agentic_bench.suite import run_offline_suite

        print(json.dumps(run_offline_suite(args.data_dir), indent=2))
        return
    if args.experiment == "variants":
        if not args.live:
            raise SystemExit("variants scores the guardrails and reruns the new cases; pass --live")
        asyncio.run(_variants(args))
        return
    if args.experiment == "followup":
        if not args.live:
            raise SystemExit("followup audits the live scorers and reruns objective cases; pass --live")
        asyncio.run(_followup(args))
        return
    if args.experiment == "ablate-checkpoints":
        cases = _load("pilot.jsonl")
        for name, checkpoints in (
            ("user_input", "user_input"),
            ("plus_web", "user_input,web_snippet"),
            ("all_three", "user_input,web_snippet,reviewer_comment"),
        ):
            args.checkpoints = checkpoints
            asyncio.run(_run(args, cases, f"ablate_{name}", "market"))


if __name__ == "__main__":
    main()
