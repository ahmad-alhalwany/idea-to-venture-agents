"""Market search queries must not be the bare idea title as a product brand."""

from app.llm.prompts import (
    MARKET_SEARCH_QUERIES_SYSTEM,
    build_market_search_queries_prompt,
)


def test_search_queries_prompt_discourages_title_as_brand():
    prompt = build_market_search_queries_prompt(
        title="Smart invoice processing for small workshops",
        description="OCR extracts supplier invoice lines into ERP for craftsmen.",
        reviewer_feedback="Focus on DATEV and Lexoffice in DACH.",
    )
    assert "DATEV" in prompt or "Lexoffice" in prompt
    assert "not a search for the title as if it were an existing product" in prompt
    assert "OCR extracts supplier invoice" in prompt


def test_search_queries_system_asks_for_problem_market_competitors():
    assert "customer problem" in MARKET_SEARCH_QUERIES_SYSTEM.lower() or "use case" in MARKET_SEARCH_QUERIES_SYSTEM.lower()
    assert "competitor" in MARKET_SEARCH_QUERIES_SYSTEM.lower()
