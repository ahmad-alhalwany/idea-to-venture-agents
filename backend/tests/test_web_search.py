"""Unit tests for zero-cost web search tool (no live network required)."""

from app.tools.web_search import (
    SearchHit,
    filter_search_hits,
    format_hits_for_prompt,
    hit_relevance,
    is_likely_ad,
    normalize_title,
)


def test_format_hits_empty():
    text = format_hits_for_prompt([])
    assert "No live web research" in text


def test_format_hits_numbered():
    hits = [
        SearchHit(title="A", url="https://a.example", snippet="alpha"),
        SearchHit(title="B", url="https://b.example", snippet="beta"),
    ]
    text = format_hits_for_prompt(hits)
    assert "[1] A" in text
    assert "https://a.example" in text
    assert "[2] B" in text


def test_format_hits_compact_truncates_snippet():
    hits = [
        SearchHit(title="A", url="https://a.example", snippet="x" * 200),
        SearchHit(title="B", url="https://b.example", snippet="y" * 200),
    ]
    text = format_hits_for_prompt(hits, max_hits=1, max_snippet=40)
    assert "[1] A" in text
    assert "[2]" not in text
    assert "x" * 40 in text
    assert "x" * 41 not in text


def test_normalize_title_splits_glued_source8_bug():
    """Regression: DDG sometimes concatenates two titles without a space."""
    glued = "European AP Automation Market Report 2024Best Invoice OCR Competitors"
    fixed = normalize_title(glued)
    assert "2024 Best" in fixed
    assert "European" in fixed
    assert "Competitors" in fixed


def test_is_likely_ad_filters_sponsored():
    ad = SearchHit(
        title="Sponsored: Buy CRM now",
        url="https://duckduckgo.com/y.js?ad=1",
        snippet="click here",
    )
    ok = SearchHit(
        title="Invoice automation market size Europe",
        url="https://example.com/report",
        snippet="AP automation growing in DACH",
    )
    assert is_likely_ad(ad) is True
    assert is_likely_ad(ok) is False


def test_filter_drops_irrelevant_ranorex_for_invoice_query():
    """Manual Groq run: Ranorex (test automation) polluted invoice market results."""
    query = "invoice OCR ERP automation Europe competitors"
    context = "Smart invoice processing for workshops"
    hits = [
        SearchHit(
            title="Ranorex Studio test automation tool",
            url="https://www.ranorex.com/product",
            snippet="UI testing for desktop and web applications",
        ),
        SearchHit(
            title="Invoice OCR and AP automation market Europe",
            url="https://example.com/ap-automation-europe",
            snippet="OCR ERP invoice processing market size DACH competitors",
        ),
        SearchHit(
            title="Anzeige: Cheap cloud hosting",
            url="https://ads.example.com/hosting",
            snippet="Sponsored advertisement for VPS",
        ),
    ]
    filtered = filter_search_hits(
        hits, query=query, context=context, max_results=5, min_relevance=0.12
    )
    urls = [h.url for h in filtered]
    assert "https://example.com/ap-automation-europe" in urls
    assert "https://www.ranorex.com/product" not in urls
    assert "https://ads.example.com/hosting" not in urls


def test_hit_relevance_prefers_topic_overlap():
    query = "invoice OCR automation"
    good = SearchHit(
        title="Invoice OCR vendors",
        url="https://a.example/ocr",
        snippet="automation of invoice capture",
    )
    bad = SearchHit(
        title="Cat photos gallery",
        url="https://b.example/cats",
        snippet="fluffy animals",
    )
    assert hit_relevance(good, query=query) > hit_relevance(bad, query=query)
