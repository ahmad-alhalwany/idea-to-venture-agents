"""Low-evidence flag when the guardrail drops most web snippets."""

from app.agents.market_analyst import is_low_evidence


def test_low_evidence_when_more_than_half_dropped():
    assert is_low_evidence(4, 1) is True
    assert is_low_evidence(4, 0) is True


def test_not_low_evidence_at_half_or_when_nothing_was_screened():
    assert is_low_evidence(4, 2) is False
    assert is_low_evidence(4, 3) is False
    assert is_low_evidence(0, 0) is False
