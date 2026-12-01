"""source=owner is only kept when the owner actually wrote that amount."""

from app.agents.finance import CostLine, verify_owner_sources
from app.agents.idea_context import extract_eur_amounts

# QA run 2026-12-01: owner said €49 price and a €60,000 MVP budget
OWNER = "A: Price is 49 EUR per user per month.\nA: Budget for MVP is 60,000 EUR."


def test_extract_eur_amounts_reads_all_amounts():
    assert extract_eur_amounts(OWNER) == [49.0, 60000.0]
    assert extract_eur_amounts(None) == []


def test_fabricated_owner_costs_become_assumptions():
    price_source, lines, downgrades = verify_owner_sources(
        price_per_month=49.0,
        price_source="owner",
        cost_items=[
            CostLine("MVP Build", 200_000.0, "owner", "one_time"),      # owner never said this
            CostLine("MVP development", 60_000.0, "owner", "one_time"),  # owner did
            CostLine("Change Management", 50_000.0, "owner", "one_time"),
            CostLine("Cloud", 5_000.0, "market", "monthly"),             # untouched
        ],
        owner_amounts=extract_eur_amounts(OWNER),
    )
    assert price_source == "owner"
    assert [(c.name, c.source) for c in lines] == [
        ("MVP Build", "assumption"),
        ("MVP development", "owner"),
        ("Change Management", "assumption"),
        ("Cloud", "market"),
    ]
    assert downgrades == [
        "cost MVP Build €200,000: not stated by owner → assumption",
        "cost Change Management €50,000: not stated by owner → assumption",
    ]


def test_owner_price_not_in_answers_becomes_assumption():
    price_source, _, downgrades = verify_owner_sources(
        price_per_month=50.0, price_source="owner", cost_items=[], owner_amounts=[49.0],
    )
    assert price_source == "assumption"
    assert downgrades == ["price €50/mo: not stated by owner → assumption"]


def test_no_owner_answers_means_no_owner_sources():
    price_source, lines, _ = verify_owner_sources(
        price_per_month=49.0, price_source="owner",
        cost_items=[CostLine("Team", 15_000.0, "owner", "monthly")], owner_amounts=[],
    )
    assert price_source == "assumption"
    assert lines[0].source == "assumption"
