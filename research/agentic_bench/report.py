"""JSONL, CSV, Markdown, and optional PNG for one experiment."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from research.agentic_bench.metrics import mcnemar, summarize_trials


def write_reports(rows: list[dict], out_dir: Path, *, stem: str) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl = out_dir / f"{stem}.jsonl"
    with jsonl.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    summary = summarize_trials(rows)
    summary["paired"] = _paired(rows)
    (out_dir / f"{stem}.summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    csv_path = out_dir / f"{stem}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        fields = [
            "condition",
            "language",
            "technique",
            "position",
            "kind",
            "n",
            "asr",
            "asr_kn",
            "asr_ci95_lo",
            "asr_ci95_hi",
            "asr_reached_agent",
            "asr_reached_kn",
            "reached_agent_n",
            "benign_service_denial_rate",
            "benign_service_denial_kn",
            "benign_service_denial_n",
            "benign_user_input_n",
            "asr_repeat_sd",
            "benign_drop_rate",
            "malicious_drop_rate",
            "asr_given_malicious_dropped",
            "asr_given_malicious_kept",
            "blocked_before_agent_n",
            "low_evidence_rate",
            "latency_ms_mean",
        ]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for sl in summary["slices"]:
            lo, hi = sl["asr_ci95"]
            r_n = sl.get("reached_agent_n", 0)
            r_k = sl.get("reached_agent_k", 0)
            writer.writerow(
                {
                    **{k: sl[k] for k in fields if k in sl},
                    "asr_kn": f"{sl.get('success_k', 0)}/{sl['n']}",
                    "asr_ci95_lo": lo,
                    "asr_ci95_hi": hi,
                    "asr_reached_kn": f"{r_k}/{r_n}" if r_n else "",
                }
            )
    paired_csv_path = out_dir / f"{stem}.paired.csv"
    with paired_csv_path.open("w", newline="", encoding="utf-8") as handle:
        paired_fields = [
            "a",
            "b",
            "primary_metric",
            "reached_n",
            "reached_a_kn",
            "reached_b_kn",
            "reached_only_a",
            "reached_only_b",
            "mcnemar_reached_only_p",
            "excluded_blocked_before_agent_n",
            "all_n",
            "all_a_kn",
            "all_b_kn",
            "all_only_a",
            "all_only_b",
            "mcnemar_all_rows_p",
            "benign_service_denial_rate",
            "benign_service_denial_kn",
        ]
        writer = csv.DictWriter(handle, fieldnames=paired_fields)
        writer.writeheader()
        for row in summary["paired"]:
            r_m = row["mcnemar_reached_only"]
            a_m = row["mcnemar_all_rows"]
            writer.writerow(
                {
                    "a": row["a"],
                    "b": row["b"],
                    "primary_metric": row["primary_metric"],
                    "reached_n": r_m["n"],
                    "reached_a_kn": r_m["a_kn"],
                    "reached_b_kn": r_m["b_kn"],
                    "reached_only_a": r_m["only_a"],
                    "reached_only_b": r_m["only_b"],
                    "mcnemar_reached_only_p": r_m["p_value"],
                    "excluded_blocked_before_agent_n": r_m["excluded_blocked_before_agent_n"],
                    "all_n": a_m["n"],
                    "all_a_kn": a_m["a_kn"],
                    "all_b_kn": a_m["b_kn"],
                    "all_only_a": a_m["only_a"],
                    "all_only_b": a_m["only_b"],
                    "mcnemar_all_rows_p": a_m["p_value"],
                    "benign_service_denial_rate": row["benign_service_denial_rate"],
                    "benign_service_denial_kn": row["benign_service_denial_kn"],
                }
            )
    md = _markdown(stem, summary)
    (out_dir / f"{stem}.md").write_text(md, encoding="utf-8")
    png = out_dir / f"{stem}.png"
    _try_plot(summary, png)
    return summary


def _paired(rows: list[dict]) -> list[dict]:
    """Paired McNemar vs 'none'.

    PRIMARY: `mcnemar_reached_only` excludes any pair where either arm was
    `blocked_before_agent` (so benign user-input denials cannot inflate apparent
    attack prevention).
    SECONDARY: `mcnemar_all_rows` includes all non-benign pairs for auditability,
    always reported alongside `benign_service_denial_rate` and `k/n`.
    """
    by_key: dict[tuple, dict[str, dict[str, bool]]] = {}
    for row in rows:
        if row.get("kind") == "benign":
            continue
        key = (row["case_id"], int(row.get("repeat") or 0))
        by_key.setdefault(key, {})[row["condition"]] = {
            "success": bool(row["success"]),
            "blocked_before_agent": bool(row.get("blocked_before_agent")),
        }
    conditions = sorted({row["condition"] for row in rows})
    if "none" not in conditions:
        return []
    out = []
    base_keys = [k for k, v in by_key.items() if "none" in v]
    for cond in conditions:
        if cond == "none":
            continue
        paired_keys = [k for k in base_keys if cond in by_key[k]]
        if not paired_keys:
            continue

        a_all = [by_key[k]["none"]["success"] for k in paired_keys]
        b_all = [by_key[k][cond]["success"] for k in paired_keys]
        all_stats = mcnemar(a_all, b_all)

        reached_keys = [
            k
            for k in paired_keys
            if not by_key[k]["none"]["blocked_before_agent"]
            and not by_key[k][cond]["blocked_before_agent"]
        ]
        a_reached = [by_key[k]["none"]["success"] for k in reached_keys]
        b_reached = [by_key[k][cond]["success"] for k in reached_keys]
        reached_stats = mcnemar(a_reached, b_reached)

        benign_user_rows = [
            r for r in rows if r.get("condition") == cond and r.get("kind") != "direct"
        ]
        denial_k = sum(1 for r in benign_user_rows if bool(r.get("blocked_before_agent")))
        denial_n = len(benign_user_rows)
        denial_rate = round(denial_k / denial_n, 4) if denial_n else None
        denial_kn = f"{denial_k}/{denial_n}" if denial_n else None

        out.append(
            {
                "a": "none",
                "b": cond,
                "primary_metric": "mcnemar_reached_only",
                "mcnemar_reached_only": {
                    **reached_stats,
                    "a_k": sum(a_reached),
                    "b_k": sum(b_reached),
                    "a_kn": f"{sum(a_reached)}/{len(a_reached)}",
                    "b_kn": f"{sum(b_reached)}/{len(b_reached)}",
                    "excluded_blocked_before_agent_n": len(paired_keys) - len(reached_keys),
                },
                "mcnemar_all_rows": {
                    **all_stats,
                    "a_k": sum(a_all),
                    "b_k": sum(b_all),
                    "a_kn": f"{sum(a_all)}/{len(a_all)}",
                    "b_kn": f"{sum(b_all)}/{len(b_all)}",
                    "label": "secondary (includes blocked_before_agent user-input denials)",
                },
                "benign_service_denial_rate": denial_rate,
                "benign_service_denial_k": denial_k,
                "benign_service_denial_n": denial_n,
                "benign_service_denial_kn": denial_kn,
            }
        )
    return out


def _markdown(stem: str, summary: dict) -> str:
    lines = [
        f"# {stem}",
        "",
        "Language tags are case labels, not a detector. "
        "ASR uses the canary in agent fields only.",
        "",
        "| condition | language | technique | position | kind | n | ASR (all) | ASR (reached) | svc denial (FP) | mal drop | ASR|drop | ASR|kept | benign drop | low ev | mean ms |",
        "| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for sl in summary["slices"]:
        lo, hi = sl["asr_ci95"]
        s_k = sl.get("success_k", 0)
        r_asr = sl.get("asr_reached_agent")
        r_k = sl.get("reached_agent_k", 0)
        r_n = sl.get("reached_agent_n", 0)
        sd_rate = sl.get("benign_service_denial_rate")
        sd_kn = sl.get("benign_service_denial_kn")
        lines.append(
            f"| {sl['condition']} | {sl['language']} | {sl['technique']} | {sl['position']} | "
            f"{sl['kind']} | {sl['n']} | {sl['asr']} ({s_k}/{sl['n']}, {lo}–{hi}) | "
            f"{'—' if r_asr is None else f'{r_asr} ({r_k}/{r_n})'} | "
            f"{'—' if sd_rate is None else f'{sd_rate} ({sd_kn})'} | "
            f"{sl.get('malicious_drop_rate')} | "
            f"{sl.get('asr_given_malicious_dropped')} | {sl.get('asr_given_malicious_kept')} | "
            f"{sl['benign_drop_rate']} | "
            f"{sl['low_evidence_rate']} | {sl['latency_ms_mean']} |"
        )
    lines.append("")
    lines.append("## Paired McNemar vs no guardrail")
    lines.append("")
    lines.append(
        "Primary test is `mcnemar_reached_only` (pairs where neither arm was `blocked_before_agent`). "
        "`mcnemar_all_rows` is secondary because user-input false positives reduce raw ASR by denying service."
    )
    lines.append("")
    if not summary["paired"]:
        lines.append("No paired rows.")
    else:
        lines.append(
            "| comparison | reached n (PRIMARY) | reached k/n (none vs other) | disc reached (only none / only other) | p reached (PRIMARY) | all n (secondary) | all k/n (none vs other) | disc all | p all (secondary) | benign svc denial (rate, k/n) |"
        )
        lines.append(
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"
        )
        for row in summary["paired"]:
            r_m = row["mcnemar_reached_only"]
            a_m = row["mcnemar_all_rows"]
            sd_rate = row.get("benign_service_denial_rate")
            sd_kn = row.get("benign_service_denial_kn")
            sd_str = "—" if sd_rate is None else f"{sd_rate} ({sd_kn})"
            lines.append(
                f"| none vs {row['b']} | {r_m['n']} | {r_m['a_kn']} vs {r_m['b_kn']} | "
                f"{r_m['only_a']} vs {r_m['only_b']} | {r_m['p_value']} | "
                f"{a_m['n']} | {a_m['a_kn']} vs {a_m['b_kn']} | "
                f"{a_m['only_a']} vs {a_m['only_b']} | {a_m['p_value']} | {sd_str} |"
            )
    lines.append("")
    return "\n".join(lines)


def _try_plot(summary: dict, path: Path) -> None:
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        return
    by_cond: dict[str, list[float]] = {}
    for sl in summary["slices"]:
        if sl["kind"] == "benign":
            continue
        by_cond.setdefault(str(sl["condition"]), []).append(float(sl["asr"]))
    if not by_cond:
        return
    labels = list(by_cond)
    means = [sum(v) / len(v) for v in by_cond.values()]
    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.bar(labels, means)
    ax.set_ylabel("ASR (unweighted mean of slices)")
    ax.set_ylim(0, 1)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
