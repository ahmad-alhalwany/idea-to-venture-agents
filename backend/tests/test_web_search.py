"""Unit tests for zero-cost web search tool (no live network required)."""

from app.tools.web_search import SearchHit, format_hits_for_prompt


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
