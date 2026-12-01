"""extract_owner_price_eur: monthly price, not budgets; thousands vs decimal separators."""

import pytest

from app.agents.idea_context import extract_owner_price_eur


@pytest.mark.parametrize(
    "text, expected",
    [
        # QA run 2026-12-01: the budget was read as a €60 price
        ("Budget for MVP is 60,000 EUR. Price is 49 EUR per user per month.", 49.0),
        ("Price is 49 EUR per user per month. Budget for MVP is 60,000 EUR.", 49.0),
        ("Budget for MVP is 60,000 EUR.", None),
        ("We need 120.000 € investment; subscription €29 per month.", 29.0),
        ("€49 per month subscription", 49.0),
        ("49€/month", 49.0),
        ("EUR 19.90 per user", 19.9),
        ("29,90 € pro Monat", 29.9),
        ("Price is 1.200 EUR per month for enterprise", 1200.0),
        ("Price is 1,500 euros a month", 1500.0),
        ("We charge 49 per month", 49.0),
        ("Price is 49 EUR.", 49.0),
        ("No price decided yet.", None),
        ("", None),
        (None, None),
    ],
)
def test_extract_owner_price(text, expected):
    assert extract_owner_price_eur(text) == expected
