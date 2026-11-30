"""Every Market insight must cite [n] or be marked assumption:."""

from app.agents.market_citations import ensure_insights_grounded, insight_is_grounded


def test_cited_insight_is_grounded():
    assert insight_is_grounded("AP market ~€500M in Europe [2]", max_source_n=3)
    assert insight_is_grounded("Competitors listed in [1] and [3]", max_source_n=3)


def test_out_of_range_cite_not_grounded():
    # Source list only has 2 entries — [8] was the UI bug surface
    assert not insight_is_grounded("See [8] for market size", max_source_n=2)


def test_assumption_prefix_is_grounded():
    assert insight_is_grounded(
        "assumption: mid-market buyers prefer SaaS", max_source_n=0
    )
    assert insight_is_grounded(
        "Assumption: consolidation continues", max_source_n=4
    )


def test_ensure_prefixes_bare_claims():
    out = ensure_insights_grounded(
        [
            "Growing demand in DACH",
            "OCR accuracy improving [1]",
            "assumption: price pressure from SAP",
            "",
        ],
        max_source_n=3,
    )
    assert out[0].startswith("assumption:")
    assert "Growing demand" in out[0]
    assert out[1] == "OCR accuracy improving [1]"
    assert out[2].lower().startswith("assumption:")


def test_ensure_with_no_sources_forces_assumption():
    out = ensure_insights_grounded(
        ["Claim without research"],
        max_source_n=0,
    )
    assert out == ["assumption: Claim without research"]
