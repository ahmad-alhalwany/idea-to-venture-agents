"""
Deployment case study export (no raw text).

From backend/:
  python -m scripts.export_guardrail_stats --out ../docs/notes/guardrail-stats

Excludes is_example ideas and seed accounts (examples/owner/reviewer @demo.local).
Optional --since / --until (ISO dates, until exclusive) drop your own test window.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

from app.db.session import MigrationsSessionLocal, migrations_engine
from app.guardrail.stats import ScreenStat, include_in_study, render_markdown, summarize, write_csv


def _parse_day(value: str | None, *, end: bool = False) -> datetime | None:
    if not value:
        return None
    day = datetime.fromisoformat(value)
    if day.tzinfo is None:
        day = day.replace(tzinfo=timezone.utc)
    return day


async def _load() -> list[ScreenStat]:
    query = text(
        """
        SELECT
            e.checkpoint,
            e.language,
            e.decision,
            e.categories,
            e.latency_ms,
            e.false_positive,
            e.created_at,
            e.text_hash_scheme,
            COALESCE(i.is_example, false) AS is_example,
            u.email AS owner_email
        FROM guardrail_events e
        LEFT JOIN ideas i ON i.id = e.idea_id
        LEFT JOIN users u ON u.id = i.owner_id
        ORDER BY e.created_at
        """
    )
    async with MigrationsSessionLocal() as session:
        result = await session.execute(query)
        rows = []
        for record in result.mappings():
            cats = record["categories"] or []
            if isinstance(cats, str):
                cats = [cats]
            rows.append(
                ScreenStat(
                    checkpoint=record["checkpoint"],
                    language=record["language"] or "unknown",
                    decision=record["decision"],
                    categories=tuple(str(c) for c in cats),
                    latency_ms=int(record["latency_ms"] or 0),
                    false_positive=bool(record["false_positive"]),
                    created_at=record["created_at"],
                    is_example=bool(record["is_example"]),
                    owner_email=record["owner_email"],
                    hash_scheme=record["text_hash_scheme"] or "",
                )
            )
        return rows


async def _main(args: argparse.Namespace) -> None:
    rows = await _load()
    kept = [
        row
        for row in rows
        if include_in_study(
            row,
            include_seed=args.include_seed,
            since=_parse_day(args.since),
            until=_parse_day(args.until),
        )
    ]
    summary = summarize(kept)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_csv(summary, out / "guardrail_stats.csv")
    md = render_markdown(summary)
    (out / "guardrail_stats.md").write_text(md, encoding="utf-8")
    print(md)
    await migrations_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Export guardrail deployment stats")
    parser.add_argument("--out", default="guardrail-stats", help="Output directory")
    parser.add_argument("--since", default=None, help="ISO date, inclusive")
    parser.add_argument("--until", default=None, help="ISO date, exclusive")
    parser.add_argument(
        "--include-seed",
        action="store_true",
        help="Include owner@demo.local, reviewer@demo.local, examples@demo.local",
    )
    args = parser.parse_args()
    asyncio.run(_main(args))


if __name__ == "__main__":
    main()
