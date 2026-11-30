"""
Web Search Tool — zero-cost DuckDuckGo via `ddgs`
=================================================

لماذا tool منفصل وليس داخل الـ Market Agent؟
    - قابل لإعادة الاستخدام لاحقاً (Critic يتحقق من ادعاء، Intake يبحث عن منتجات مشابهة)
    - سهل الـ mock في الـ tests
    - الفشل graceful: قائمة فارغة بدل كسر الـ pipeline

لماذا DuckDuckGo وليس SerpAPI؟
    Zero-cost constraint — لا مفاتيح مدفوعة.

Quality filters (Priority #3 LLM quality):
    - Drop obvious ads / sponsored URLs
    - Drop low-relevance hits (e.g. Ranorex when researching invoices)
    - Normalize glued titles (DDG HTML sometimes concatenates two results)
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from urllib.parse import urlparse

from ddgs import DDGS
from ddgs.exceptions import DDGSException


@dataclass(frozen=True)
class SearchHit:
    title: str
    url: str
    snippet: str


# URL / host patterns that are ads, trackers, or low-value SERP junk
_AD_HOST_FRAGMENTS = (
    "duckduckgo.com/y.js",
    "doubleclick.",
    "googlesyndication.",
    "googleadservices.",
    "adservice.",
    "adnxs.",
    "taboola.",
    "outbrain.",
    "sponsored.",
    "/aclk?",
    "utm_medium=cpc",
    "utm_source=adwords",
)

_AD_TITLE_MARKERS = (
    "sponsored",
    "advertisement",
    "anzeige",
    "werbung",
)

# CamelCase glue between two titles: "...2024Best..." or "...ReportCompetitor..."
_GLUED_TITLE_RE = re.compile(
    r"(?<=[a-z0-9])(?=[A-Z][a-z])|(?<=[A-Za-z])(?=[A-Z]{2,})"
)


def normalize_title(title: str) -> str:
    """
    Fix DDG 'titles stuck together' (bug seen on late sources, e.g. #8).
    Inserts a space at glued WordWord boundaries; collapses whitespace.
    """
    t = (title or "").strip()
    if not t:
        return t
    # Prefer splitting on glued camelCase rather than inventing content
    spaced = _GLUED_TITLE_RE.sub(" ", t)
    spaced = re.sub(r"\s{2,}", " ", spaced).strip()
    # If still absurdly long with no spaces, hard-truncate for prompt safety
    if " " not in spaced and len(spaced) > 120:
        return spaced[:117] + "..."
    return spaced


def is_likely_ad(hit: SearchHit) -> bool:
    url_l = (hit.url or "").lower()
    title_l = (hit.title or "").lower()
    snippet_l = (hit.snippet or "").lower()
    if any(frag in url_l for frag in _AD_HOST_FRAGMENTS):
        return True
    blob = f"{title_l} {snippet_l}"
    if any(m in blob for m in _AD_TITLE_MARKERS):
        return True
    return False


_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "from", "that", "this", "are", "was",
        "will", "have", "has", "not", "but", "you", "your", "our", "their",
        "http", "https", "www", "com", "org", "html",
        # Too generic for market research — cause false positives (Ranorex)
        "market", "markets", "europe", "european", "dach", "competitor",
        "competitors", "competition", "product", "products", "tool", "tools",
        "software", "platform", "solution", "solutions", "company", "companies",
        "automation", "automated", "digital", "online", "cloud", "data",
        "report", "analysis", "guide", "best", "size", "growth",
    }
)


def _tokenize(text: str) -> set[str]:
    return {
        t
        for t in re.findall(r"[a-z0-9]{3,}", (text or "").lower())
        if t not in _STOPWORDS
    }


def hit_relevance(hit: SearchHit, *, query: str, context: str = "") -> float:
    """
    Rough keyword overlap in [0, 1] using distinctive tokens only.
    Low scores → drop (irrelevant verticals like Ranorex for invoice ideas).
    """
    wanted = _tokenize(f"{query} {context}")
    if not wanted:
        return 0.5
    hay = _tokenize(f"{hit.title} {hit.snippet} {hit.url}")
    if not hay:
        return 0.0
    overlap = float(len(wanted & hay))
    # Host token bonus: domain keywords often match the topic
    host = urlparse(hit.url).netloc.lower().replace("www.", "")
    host_tokens = _tokenize(host.replace(".", " ").replace("-", " "))
    overlap += 0.5 * len(wanted & host_tokens)
    # Require at least one distinctive token match when query has any
    if overlap < 1.0:
        return 0.0
    return min(1.0, overlap / max(2.0, min(6.0, float(len(wanted)))))


def filter_search_hits(
    hits: list[SearchHit],
    *,
    query: str,
    context: str = "",
    max_results: int = 5,
    min_relevance: float = 0.15,
) -> list[SearchHit]:
    """Drop ads + low-relevance junk; keep order by relevance then original."""
    cleaned: list[tuple[float, int, SearchHit]] = []
    for idx, raw in enumerate(hits):
        title = normalize_title(raw.title)
        hit = SearchHit(title=title or raw.url, url=raw.url, snippet=raw.snippet)
        if not hit.url:
            continue
        if is_likely_ad(hit):
            continue
        score = hit_relevance(hit, query=query, context=context)
        if score < min_relevance:
            continue
        cleaned.append((score, idx, hit))
    cleaned.sort(key=lambda t: (-t[0], t[1]))
    return [h for _, _, h in cleaned[:max_results]]


def _search_sync(query: str, max_results: int) -> list[SearchHit]:
    """
    استدعاء متزامن لـ DDGS.
    نجرب backends متعددة لأن الافتراضي قد يعيد No results على بعض الشبكات.
    Over-fetch slightly so filters still have enough candidates.
    """
    backends = ("lite", "html", "auto")
    last_error: Exception | None = None
    fetch_n = max(max_results * 3, max_results)

    for backend in backends:
        try:
            raw = list(
                DDGS().text(query, max_results=fetch_n, backend=backend)
            )
            hits: list[SearchHit] = []
            for item in raw:
                title = normalize_title((item.get("title") or "").strip())
                url = (item.get("href") or item.get("link") or "").strip()
                snippet = (item.get("body") or item.get("snippet") or "").strip()
                if not url:
                    continue
                hits.append(
                    SearchHit(title=title or url, url=url, snippet=snippet[:400])
                )
            if hits:
                return hits
        except DDGSException as exc:
            last_error = exc
            continue
        except Exception as exc:
            last_error = exc
            continue

    if last_error:
        print(f"⚠️  web_search failed for '{query[:60]}': {last_error}")
    return []


async def search_web(
    query: str,
    max_results: int = 5,
    *,
    context: str = "",
    filter_noise: bool = True,
) -> list[SearchHit]:
    """
    بحث ويب async-friendly (DDGS sync → asyncio.to_thread).
    لا يرمي استثناء للـ caller — يعيد [] عند الفشل.
    """
    q = (query or "").strip()
    if not q:
        return []
    try:
        raw = await asyncio.to_thread(_search_sync, q, max_results)
    except Exception as exc:
        print(f"⚠️  web_search unexpected error: {exc}")
        return []
    if not filter_noise:
        return raw[:max_results]
    return filter_search_hits(
        raw,
        query=q,
        context=context,
        max_results=max_results,
    )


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
        title = normalize_title(h.title)
        lines.append(f"[{i}] {title}\n    URL: {h.url}\n    Snippet: {snippet}")
    return "\n".join(lines)
