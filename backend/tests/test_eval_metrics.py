"""Unit tests for eval regression metrics/compare (no LLM)."""

from tests.evals.metrics import build_metrics, compare_metrics


def _t(nodeid: str, outcome: str) -> dict:
    return {"nodeid": nodeid, "outcome": outcome, "duration_s": 0.01}


def test_build_metrics_schema_per_agent():
    tests = [
        _t("tests/evals/test_evaluator.py::test_schema_has_required_fields[eval-001]", "passed"),
        _t("tests/evals/test_evaluator.py::test_schema_score_in_valid_range[eval-001]", "passed"),
        _t("tests/evals/test_market_analyst.py::test_market_schema_required_fields[eval-001]", "passed"),
        _t("tests/evals/test_evaluator.py::test_quality_strong_ideas_score_high[eval-001]", "skipped"),
        _t("tests/evals/test_evaluator.py::test_quality_relative_ordering", "skipped"),
    ]
    m = build_metrics(tests, has_real_llm=False)
    assert m["mode"] == "mock"
    assert m["agents"]["evaluator"]["schema_pass_rate"] == 1.0
    assert m["agents"]["evaluator"]["quality_pass_rate"] is None  # none ran
    assert m["overall"]["schema_pass_rate"] == 1.0


def test_compare_detects_schema_regression():
    baseline = {
        "mode": "mock",
        "overall": {"schema_pass_rate": 1.0, "quality_pass_rate": None, "ordering_pass_rate": None},
        "agents": {
            "evaluator": {
                "schema_pass_rate": 1.0,
                "quality_pass_rate": None,
                "ordering_pass_rate": None,
            }
        },
    }
    current = {
        "mode": "mock",
        "overall": {"schema_pass_rate": 0.9, "quality_pass_rate": None, "ordering_pass_rate": None},
        "agents": {
            "evaluator": {
                "schema_pass_rate": 0.9,
                "quality_pass_rate": None,
                "ordering_pass_rate": None,
            }
        },
    }
    ok, msgs = compare_metrics(current, baseline)
    assert ok is False
    assert any("schema_pass_rate" in m for m in msgs)


def test_compare_allows_quality_drop_within_threshold():
    baseline = {
        "mode": "real",
        "overall": {"schema_pass_rate": 1.0, "quality_pass_rate": 1.0, "ordering_pass_rate": 1.0},
        "agents": {},
    }
    current = {
        "mode": "real",
        "overall": {"schema_pass_rate": 1.0, "quality_pass_rate": 0.92, "ordering_pass_rate": 1.0},
        "agents": {},
    }
    ok, _ = compare_metrics(current, baseline)
    assert ok is True
