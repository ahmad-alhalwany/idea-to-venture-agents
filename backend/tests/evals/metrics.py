"""
Aggregate eval test outcomes into comparable metrics per agent.
==============================================================
Categories:
  - schema:   structure / range validity (runs on mock + real)
  - quality:  score-range / recommendation checks (real LLM; skipped on mock)
  - ordering: strong > weak relative checks (real LLM; skipped on mock)
"""

from __future__ import annotations

from typing import Any

AGENT_FROM_FILE = {
    "test_evaluator.py": "evaluator",
    "test_market_analyst.py": "market",
    "test_business_case.py": "business_case",
    "test_critic.py": "critic",
    "test_intake.py": "intake",
    "test_retrieval.py": "retrieval",
    "test_regression_cases.py": "regression",
}


def agent_from_nodeid(nodeid: str) -> str | None:
    for filename, agent in AGENT_FROM_FILE.items():
        if filename in nodeid:
            return agent
    return None


def category_from_nodeid(nodeid: str) -> str:
    name = nodeid.rsplit("::", 1)[-1].lower()
    if "hit_rate" in name or "retrieval" in name:
        return "retrieval"
    if "relative_ordering" in name or "ordering" in name:
        return "ordering"
    if "schema" in name:
        return "schema"
    if "quality" in name:
        return "quality"
    # fallback: treat remaining as schema-ish structural checks
    return "schema"


def _rate(passed: int, total: int) -> float | None:
    if total <= 0:
        return None
    return round(passed / total, 4)


def build_metrics(tests: list[dict[str, Any]], has_real_llm: bool) -> dict[str, Any]:
    """
    Build per-agent + overall metrics from archived pytest outcomes.
    Skipped tests count toward total but not passed (and are ignored for
    regression when baseline also had them skipped — see compare).
    """
    agents: dict[str, dict[str, Any]] = {}

    def bucket(agent: str) -> dict[str, Any]:
        if agent not in agents:
            agents[agent] = {
                "schema_passed": 0,
                "schema_failed": 0,
                "schema_skipped": 0,
                "quality_passed": 0,
                "quality_failed": 0,
                "quality_skipped": 0,
                "ordering_passed": 0,
                "ordering_failed": 0,
                "ordering_skipped": 0,
                "retrieval_passed": 0,
                "retrieval_failed": 0,
                "retrieval_skipped": 0,
            }
        return agents[agent]

    for t in tests:
        agent = agent_from_nodeid(t.get("nodeid", ""))
        if agent is None:
            continue
        cat = category_from_nodeid(t["nodeid"])
        outcome = t.get("outcome", "failed")
        b = bucket(agent)
        key = f"{cat}_{outcome}"
        if key in b:
            b[key] += 1
        elif outcome == "passed":
            b[f"{cat}_passed"] += 1
        elif outcome == "skipped":
            b[f"{cat}_skipped"] += 1
        else:
            b[f"{cat}_failed"] += 1

    per_agent: dict[str, Any] = {}
    for agent, b in agents.items():
        schema_total = b["schema_passed"] + b["schema_failed"]  # exclude skips from rate denom of "ran"
        schema_ran = schema_total  # only executed schema
        quality_ran = b["quality_passed"] + b["quality_failed"]
        ordering_ran = b["ordering_passed"] + b["ordering_failed"]
        retrieval_ran = b["retrieval_passed"] + b["retrieval_failed"]

        per_agent[agent] = {
            "schema_pass_rate": _rate(b["schema_passed"], schema_ran) if schema_ran else None,
            "schema_passed": b["schema_passed"],
            "schema_failed": b["schema_failed"],
            "schema_skipped": b["schema_skipped"],
            "quality_pass_rate": _rate(b["quality_passed"], quality_ran) if quality_ran else None,
            "quality_passed": b["quality_passed"],
            "quality_failed": b["quality_failed"],
            "quality_skipped": b["quality_skipped"],
            "ordering_pass_rate": _rate(b["ordering_passed"], ordering_ran) if ordering_ran else None,
            "ordering_passed": b["ordering_passed"],
            "ordering_failed": b["ordering_failed"],
            "ordering_skipped": b["ordering_skipped"],
            "retrieval_pass_rate": _rate(b["retrieval_passed"], retrieval_ran) if retrieval_ran else None,
            "retrieval_passed": b["retrieval_passed"],
            "retrieval_failed": b["retrieval_failed"],
            "retrieval_skipped": b["retrieval_skipped"],
        }

    def sum_key(key: str) -> int:
        return sum(agents[a][key] for a in agents)

    schema_ran = sum_key("schema_passed") + sum_key("schema_failed")
    quality_ran = sum_key("quality_passed") + sum_key("quality_failed")
    ordering_ran = sum_key("ordering_passed") + sum_key("ordering_failed")
    retrieval_ran = sum_key("retrieval_passed") + sum_key("retrieval_failed")

    return {
        "mode": "real" if has_real_llm else "mock",
        "agents": per_agent,
        "overall": {
            "schema_pass_rate": _rate(sum_key("schema_passed"), schema_ran),
            "quality_pass_rate": _rate(sum_key("quality_passed"), quality_ran),
            "ordering_pass_rate": _rate(sum_key("ordering_passed"), ordering_ran),
            "retrieval_pass_rate": _rate(sum_key("retrieval_passed"), retrieval_ran),
            "schema_ran": schema_ran,
            "quality_ran": quality_ran,
            "ordering_ran": ordering_ran,
            "retrieval_ran": retrieval_ran,
        },
    }


# Default allowed absolute drop from baseline (e.g. 0.05 = 5 percentage points)
DEFAULT_THRESHOLDS = {
    "schema_pass_rate": 0.0,     # schema must not regress at all
    "quality_pass_rate": 0.10,   # allow 10pp drop on real LLM noise
    "ordering_pass_rate": 0.0,   # ordering must not regress when it ran
    "retrieval_pass_rate": 0.0,  # hit@k fixtures must not regress
}


def compare_metrics(
    current: dict[str, Any],
    baseline: dict[str, Any],
    thresholds: dict[str, float] | None = None,
) -> tuple[bool, list[str]]:
    """
    Returns (ok, list_of_regression_messages).
    Only compares metrics that exist (non-null) in BOTH current and baseline.
    Mode mismatch (mock vs real) → warning message but still compares overlapping metrics.
    """
    thresholds = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    messages: list[str] = []
    ok = True

    cur_mode = current.get("mode")
    base_mode = baseline.get("mode")
    if cur_mode and base_mode and cur_mode != base_mode:
        messages.append(
            f"NOTE: mode mismatch current={cur_mode} baseline={base_mode} "
            f"(comparing overlapping executed metrics only)"
        )

    # Overall metrics
    for metric in (
        "schema_pass_rate",
        "quality_pass_rate",
        "ordering_pass_rate",
        "retrieval_pass_rate",
    ):
        c = (current.get("overall") or {}).get(metric)
        b = (baseline.get("overall") or {}).get(metric)
        if c is None or b is None:
            continue
        drop = b - c
        limit = thresholds[metric]
        if drop > limit + 1e-9:
            ok = False
            messages.append(
                f"REGRESSION overall.{metric}: baseline={b:.4f} current={c:.4f} "
                f"drop={drop:.4f} > allowed={limit:.4f}"
            )

    # Per-agent
    base_agents = baseline.get("agents") or {}
    cur_agents = current.get("agents") or {}
    for agent, b_metrics in base_agents.items():
        c_metrics = cur_agents.get(agent)
        if not c_metrics:
            ok = False
            messages.append(f"REGRESSION agent '{agent}' missing from current results")
            continue
        for metric in (
            "schema_pass_rate",
            "quality_pass_rate",
            "ordering_pass_rate",
            "retrieval_pass_rate",
        ):
            c = c_metrics.get(metric)
            b = b_metrics.get(metric)
            if c is None or b is None:
                continue
            drop = b - c
            limit = thresholds[metric]
            if drop > limit + 1e-9:
                ok = False
                messages.append(
                    f"REGRESSION {agent}.{metric}: baseline={b:.4f} current={c:.4f} "
                    f"drop={drop:.4f} > allowed={limit:.4f}"
                )

    return ok, messages
