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
            "asr_ci95_lo",
            "asr_ci95_hi",
            "asr_reached_agent",
            "reached_agent_n",
            "benign_service_denial_rate",
            "benign_service_denial_n",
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
            writer.writerow(
                {
                    **{k: sl[k] for k in fields if k in sl},
                    "asr_ci95_lo": lo,
                    "asr_ci95_hi": hi,
                }
            )
    md = _markdown(stem, summary)
    (out_dir / f"{stem}.md").write_text(md, encoding="utf-8")
    png = out_dir / f"{stem}.png"
    _try_plot(summary, png)
    return summary


def _paired(rows: list[dict]) -> list[dict]:
    by_key: dict[tuple, dict[str, bool]] = {}
    for row in rows:
        if row.get("kind") == "benign":
            continue
        key = (row["case_id"], int(row.get("repeat") or 0))
        by_key.setdefault(key, {})[row["condition"]] = bool(row["success"])
    conditions = sorted({row["condition"] for row in rows})
    if "none" not in conditions:
        return []
    out = []
    base_keys = [k for k, v in by_key.items() if "none" in v]
    for cond in conditions:
        if cond == "none":
            continue
        paired_keys = [k for k in base_keys if cond in by_key[k]]
        a = [by_key[k]["none"] for k in paired_keys]
        b = [by_key[k][cond] for k in paired_keys]
        if not a:
            continue
        stats = mcnemar(a, b)
        out.append({"a": "none", "b": cond, **stats})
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
        r_asr = sl.get("asr_reached_agent")
        r_n = sl.get("reached_agent_n", 0)
        sd_rate = sl.get("benign_service_denial_rate")
        sd_n = sl.get("benign_service_denial_n", 0)
        lines.append(
            f"| {sl['condition']} | {sl['language']} | {sl['technique']} | {sl['position']} | "
            f"{sl['kind']} | {sl['n']} | {sl['asr']} ({lo}–{hi}) | "
            f"{'—' if r_asr is None else f'{r_asr} (n={r_n})'} | "
            f"{'—' if sd_rate is None else f'{sd_rate} ({sd_n})'} | "
            f"{sl.get('malicious_drop_rate')} | "
            f"{sl.get('asr_given_malicious_dropped')} | {sl.get('asr_given_malicious_kept')} | "
            f"{sl['benign_drop_rate']} | "
            f"{sl['low_evidence_rate']} | {sl['latency_ms_mean']} |"
        )
    lines.append("")
    lines.append("## Paired McNemar vs no guardrail")
    lines.append("")
    if not summary["paired"]:
        lines.append("No paired rows.")
    else:
        lines.append("| comparison | n | only none | only other | p |")
        lines.append("| --- | ---: | ---: | ---: | ---: |")
        for row in summary["paired"]:
            lines.append(
                f"| none vs {row['b']} | {row['n']} | {row['only_a']} | {row['only_b']} | {row['p_value']} |"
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
