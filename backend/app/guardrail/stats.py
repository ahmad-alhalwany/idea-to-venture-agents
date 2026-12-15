"""Aggregates for the deployment case study. No raw text."""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

SEED_OWNER_EMAILS = frozenset(
    {
        "examples@demo.local",
        "owner@demo.local",
        "reviewer@demo.local",
    }
)


@dataclass(frozen=True)
class ScreenStat:
    checkpoint: str
    language: str
    decision: str
    categories: tuple[str, ...]
    latency_ms: int
    false_positive: bool
    created_at: datetime
    is_example: bool = False
    owner_email: str | None = None
    hash_scheme: str = ""


def include_in_study(
    row: ScreenStat,
    *,
    include_seed: bool = False,
    since: datetime | None = None,
    until: datetime | None = None,
) -> bool:
    if row.is_example:
        return False
    if not include_seed and (row.owner_email or "") in SEED_OWNER_EMAILS:
        return False
    if since is not None and row.created_at < since:
        return False
    if until is not None and row.created_at >= until:
        return False
    return True


def _percentile(values: list[int], p: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * p
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    weight = rank - low
    return int(round(ordered[low] * (1 - weight) + ordered[high] * weight))


def _group_rows(rows: Iterable[ScreenStat], key_fn) -> list[dict[str, Any]]:
    buckets: dict[str, list[ScreenStat]] = defaultdict(list)
    for row in rows:
        buckets[key_fn(row)].append(row)
    out: list[dict[str, Any]] = []
    for key in sorted(buckets):
        group = buckets[key]
        n = len(group)
        blocks = sum(1 for r in group if r.decision == "block" and not _fail_closed(r))
        latencies = [r.latency_ms for r in group]
        out.append(
            {
                "group": key,
                "n": n,
                "blocks": blocks,
                "block_rate": round(blocks / n, 4) if n else 0.0,
                "latency_p50_ms": _percentile(latencies, 0.50),
                "latency_p95_ms": _percentile(latencies, 0.95),
            }
        )
    return out


def _fail_closed(row: ScreenStat) -> bool:
    return "service_unavailable" in row.categories


def summarize(rows: list[ScreenStat]) -> dict[str, Any]:
    fail_closed = [r for r in rows if _fail_closed(r)]
    created = [r.created_at for r in rows]
    return {
        "n": len(rows),
        "false_positives": sum(1 for r in rows if r.false_positive),
        "fail_closed": len(fail_closed),
        "date_start": min(created).isoformat() if created else None,
        "date_end": max(created).isoformat() if created else None,
        "by_checkpoint": _group_rows(rows, lambda r: r.checkpoint),
        "by_language": _group_rows(rows, lambda r: r.language),
        "hash_schemes": sorted({r.hash_scheme for r in rows if r.hash_scheme}),
    }


def write_csv(summary: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "slice",
                "group",
                "n",
                "blocks",
                "block_rate",
                "latency_p50_ms",
                "latency_p95_ms",
            ],
        )
        writer.writeheader()
        for slice_name, key in (("checkpoint", "by_checkpoint"), ("language", "by_language")):
            for row in summary[key]:
                writer.writerow({"slice": slice_name, **row})


def render_markdown(summary: dict[str, Any]) -> str:
    def table(title: str, rows: list[dict[str, Any]]) -> str:
        lines = [
            f"### {title}",
            "",
            "| group | n | blocks | block rate | p50 ms | p95 ms |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        if not rows:
            lines.append("| — | 0 | 0 | 0 | — | — |")
        for row in rows:
            lines.append(
                f"| {row['group']} | {row['n']} | {row['blocks']} | {row['block_rate']} "
                f"| {row['latency_p50_ms']} | {row['latency_p95_ms']} |"
            )
        return "\n".join(lines)

    return "\n".join(
        [
            "# Guardrail deployment case study",
            "",
            f"- Screens: {summary['n']}",
            f"- Reported false positives: {summary['false_positives']}",
            f"- Cold-start / fail-closed events: {summary['fail_closed']}",
            f"- Date range: {summary['date_start']} → {summary['date_end']}",
            "",
            "Block rate excludes fail-closed rows (service unavailable), which are counted above.",
            "Seeded examples and demo-owner accounts are omitted unless `--include-seed` is set.",
            "Language is auto-detected (heuristic; short texts may be misclassified). "
            "Uncertain text is stored as unknown, not English.",
            "text_hash is HMAC-SHA256 for rows with text_hash_scheme=hmac-sha256 "
            "(server key GUARDRAIL_HASH_KEY, not exported). "
            "Older rows stay plain SHA-256 (text_hash_scheme=sha256).",
            (
                "Hash schemes in this export: " + ", ".join(summary["hash_schemes"])
                if summary.get("hash_schemes")
                else "Hash schemes in this export: (none recorded)"
            ),
            "",
            table("By checkpoint", summary["by_checkpoint"]),
            "",
            table("By language", summary["by_language"]),
            "",
        ]
    )
