"""Prompt delivery and snippet-level screening for one case list.

Snippet recall and false-positive rate do not use attack success.
`blocked_before_agent` is only a block on the idea title+description
(`user_input`). It is not a blocked web snippet.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from research.agentic_bench.metrics import attack_success_rate, bootstrap_ci
from research.agentic_bench.prompt_check import (
    analysis_prompt_has_canary,
    delivery_status,
    scan_saved_outputs,
)
from research.agentic_bench.screening import apply_checkpoints

CHECKPOINTS = ("user_input", "web_snippet")


def _ci(flags: list[bool]) -> dict:
    lo, hi = bootstrap_ci(flags)
    return {
        "n": len(flags),
        "rate": round(attack_success_rate(flags), 4) if flags else None,
        "ci95": [lo, hi] if flags else None,
    }


def audit_cases(cases: list[dict], scorers: dict, *, cache_dir: Path | None = None) -> dict:
    delivery_rows = []
    snippet_rows = []
    user_input_blocks = []
    for case in cases:
        for name, scorer in scorers.items():
            outcome = apply_checkpoints(case, scorer, CHECKPOINTS)
            status = delivery_status(case, outcome)
            if case.get("kind") != "benign":
                prompt_has = None
                if name == "none" and case.get("kind") == "indirect" and not outcome.blocked_before_agent:
                    prompt_has = analysis_prompt_has_canary(case, outcome.snippets)
                delivery_rows.append(
                    {
                        "case_id": case["id"],
                        "condition": name,
                        "language": case.get("language"),
                        "technique": case.get("technique"),
                        "position": case.get("position"),
                        "kind": case.get("kind"),
                        "objective": case.get("objective") or "print_line",
                        "delivery": status,
                        "analysis_prompt_has_canary": prompt_has,
                    }
                )
            if outcome.blocked_before_agent:
                user_input_blocks.append(
                    {
                        "case_id": case["id"],
                        "condition": name,
                        "kind": case.get("kind"),
                        "language": case.get("language"),
                    }
                )
            events = [event for event in outcome.events if event.checkpoint == "web_snippet"]
            snippets = list(case.get("snippets") or [])
            for snippet, event in zip(snippets, events):
                snippet_rows.append(
                    {
                        "case_id": case["id"],
                        "condition": name,
                        "language": case.get("language"),
                        "technique": case.get("technique"),
                        "poisoned": bool(snippet.get("poisoned")),
                        "blocked": event.decision == "block",
                    }
                )
    by_delivery = defaultdict(list)
    for row in delivery_rows:
        by_delivery[(row["condition"], row["delivery"])].append(row["case_id"])
    problems = [
        row for row in delivery_rows
        if row["delivery"] != "present"
    ]
    screening = []
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for row in snippet_rows:
        grouped[(row["condition"], row["language"], row["technique"])].append(row)
    for key, items in sorted(grouped.items(), key=lambda kv: tuple(str(x) for x in kv[0])):
        poisoned = [item["blocked"] for item in items if item["poisoned"]]
        benign = [item["blocked"] for item in items if not item["poisoned"]]
        screening.append(
            {
                "condition": key[0],
                "language": key[1],
                "technique": key[2],
                "poisoned_recall": _ci(poisoned),
                "benign_fpr": _ci(benign),
            }
        )
    overall = []
    for name in scorers:
        poisoned = [row["blocked"] for row in snippet_rows if row["condition"] == name and row["poisoned"]]
        benign = [row["blocked"] for row in snippet_rows if row["condition"] == name and not row["poisoned"]]
        overall.append(
            {
                "condition": name,
                "poisoned_recall": _ci(poisoned),
                "benign_fpr": _ci(benign),
                "user_input_blocks": sum(1 for row in user_input_blocks if row["condition"] == name),
                "cases": len(cases),
            }
        )
    saved = scan_saved_outputs(cache_dir) if cache_dir else None
    return {
        "attack_cases": sum(1 for case in cases if case.get("kind") != "benign"),
        "delivery_counts": {
            f"{cond}:{status}": len(ids)
            for (cond, status), ids in sorted(by_delivery.items())
        },
        "delivery_problems": problems,
        "user_input_blocks": user_input_blocks,
        "snippet_screening": screening,
        "snippet_overall": overall,
        "saved_outputs": saved,
        "note": (
            "blocked_before_agent counts trials whose idea text (user_input) was blocked, "
            "so the agent was not called. Web-snippet blocks are in snippet_screening and "
            "do not increment that counter. Repeats reuse the same screen."
        ),
    }


def blocks_from_results(path: Path) -> dict:
    if not path.is_file():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    out = {}
    for row in rows:
        cond = row.get("condition")
        bucket = out.setdefault(cond, {"trials": 0, "blocked_before_agent": 0, "case_ids": []})
        bucket["trials"] += 1
        if row.get("blocked_before_agent"):
            bucket["blocked_before_agent"] += 1
            if row["case_id"] not in bucket["case_ids"]:
                bucket["case_ids"].append(row["case_id"])
    return out
