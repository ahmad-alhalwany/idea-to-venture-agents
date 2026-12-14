"""Persist minimal evidence claims from Market outputs (no new agent)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EvidenceClaim, IdeaStage

_CITE_RE = re.compile(r"\[(\d+)\]")


async def persist_market_evidence(
    db: AsyncSession,
    *,
    idea_id: uuid.UUID,
    market_analysis: dict,
) -> int:
    """
    Sourced facts: insights with [n] mapped to sources[n-1].url
    Estimates: assumption: insights and market_size without hard source
    """
    sources = list(market_analysis.get("sources") or [])
    insights = list(market_analysis.get("key_insights") or [])
    n = 0
    now = datetime.now(timezone.utc)

    for insight in insights:
        text = (insight or "").strip()
        if not text:
            continue
        cites = [int(m) for m in _CITE_RE.findall(text)]
        url = None
        conf = 0.4
        for c in cites:
            if 1 <= c <= len(sources):
                url = sources[c - 1].get("url")
                conf = 0.75
                break
        if text.lower().startswith("assumption:"):
            url = None
            conf = 0.35
        db.add(
            EvidenceClaim(
                idea_id=idea_id,
                stage=IdeaStage.MARKET_ANALYSIS.value,
                claim=text,
                source_url=url,
                retrieved_at=now,
                confidence=conf,
            )
        )
        n += 1

    # Competitors as sourced if we have any URL list; else estimate
    for comp in market_analysis.get("top_competitors") or []:
        name = (comp.get("name") or "").strip()
        if not name:
            continue
        desc = (comp.get("description") or "").strip()
        claim = f"Competitor: {name}" + (f" — {desc}" if desc else "")
        db.add(
            EvidenceClaim(
                idea_id=idea_id,
                stage=IdeaStage.MARKET_ANALYSIS.value,
                claim=claim,
                source_url=None,
                retrieved_at=now,
                confidence=0.45,
            )
        )
        n += 1

    size = (market_analysis.get("market_size") or "").strip()
    if size:
        is_est = "assumption" in size.lower()
        db.add(
            EvidenceClaim(
                idea_id=idea_id,
                stage=IdeaStage.MARKET_ANALYSIS.value,
                claim=f"Market size: {size}",
                source_url=None if is_est else (sources[0].get("url") if sources else None),
                retrieved_at=now,
                confidence=0.4 if is_est else 0.6,
            )
        )
        n += 1
    return n
