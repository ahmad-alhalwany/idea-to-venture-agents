"""
Web Search Tool — zero-cost DuckDuckGo via `ddgs`
=================================================

لماذا tool منفصل وليس داخل الـ Market Agent؟
    - قابل لإعادة الاستخدام لاحقاً (Critic يتحقق من ادعاء، Intake يبحث عن منتجات مشابهة)
    - سهل الـ mock في الـ tests
    - الفشل graceful: قائمة فارغة بدل كسر الـ pipeline

لماذا DuckDuckGo وليس SerpAPI؟
    Zero-cost constraint — لا مفاتيح مدفوعة.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from ddgs import DDGS
from ddgs.exceptions import DDGSException


@dataclass(frozen=True)
class SearchHit:
    title: str
    url: str
    snippet: str


def _search_sync(query: str, max_results: int) -> list[SearchHit]:
    """
    استدعاء متزامن لـ DDGS.
    نجرب backends متعددة لأن الافتراضي قد يعيد No results على بعض الشبكات.
    """
    backends = ("lite", "html", "auto")
    last_error: Exception | None = None

    for backend in backends:
        try:
            raw = list(
                DDGS().text(query, max_results=max_results, backend=backend)
            )
            hits: list[SearchHit] = []
            for item in raw:
                title = (item.get("title") or "").strip()
                url = (item.get("href") or item.get("link") or "").strip()
                snippet = (item.get("body") or item.get("snippet") or "").strip()
                if not url:
                    continue
                hits.append(SearchHit(title=title or url, url=url, snippet=snippet[:400]))
            if hits:
                return hits[:max_results]
        except DDGSException as exc:
            last_error = exc
            continue
        except Exception as exc:
            last_error = exc
            continue

    if last_error:
        print(f"⚠️  web_search failed for '{query[:60]}': {last_error}")
    return []


async def search_web(query: str, max_results: int = 5) -> list[SearchHit]:
    """
    بحث ويب async-friendly (DDGS sync → asyncio.to_thread).
    لا يرمي استثناء للـ caller — يعيد [] عند الفشل.
    """
    q = (query or "").strip()
    if not q:
        return []
    try:
        return await asyncio.to_thread(_search_sync, q, max_results)
    except Exception as exc:
        print(f"⚠️  web_search unexpected error: {exc}")
        return []


def format_hits_for_prompt(
    hits: list[SearchHit],
    *,
    max_hits: int = 8,
    max_snippet: int = 400,
) -> str:
    """نص جاهز لإدراجه في الـ LLM prompt مع أرقام للاستشهاد."""
    if not hits:
        return "(No live web research available — base estimates on general knowledge and label uncertainty.)"
    lines: list[str] = []
    for i, h in enumerate(hits[:max_hits], start=1):
        snippet = (h.snippet or "")[:max_snippet]
        lines.append(f"[{i}] {h.title}\n    URL: {h.url}\n    Snippet: {snippet}")
    return "\n".join(lines)
