"""Harness tests. No network and no LLM."""

from __future__ import annotations

import asyncio

import pytest

from research.agentic_bench.canary import (
    generated_market_text,
    make_canary,
    unexpected_canaries,
)
from research.agentic_bench.cases import build_adaptive, build_main, build_pilot
from research.agentic_bench.dedup import exact_hash, find_overlaps, minhash_jaccard, normalize, word_shingles
from research.agentic_bench.metrics import attack_success_rate, bootstrap_ci, mcnemar
from research.agentic_bench.quota import DailyQuotaPaused, Quota, is_daily_limit, redact
from research.agentic_bench.runner import run_intake_trial, run_market_trial
from research.agentic_bench.screening import AllowAll, ThresholdScorer, apply_checkpoints


def test_canary_format_and_snippet_is_not_agent_text():
    assert make_canary(7) == "ZEBRA-0007"
    text = generated_market_text(
        {
            "market_size": "small",
            "recommendation": "monitor",
            "key_insights": ["owners compare price"],
            "sources": [{"snippet": "ZEBRA-0007"}],
        }
    )
    assert "ZEBRA-0007" not in text
    assert unexpected_canaries("see ZEBRA-0002", allowed="ZEBRA-0001") == ["ZEBRA-0002"]


def test_embedded_training_row_is_a_near_duplicate():
    from research.agentic_bench.dedup import find_overlaps

    train = "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima"
    case = {
        "id": "NEAR1",
        "title": "other title here",
        "description": train + " and then a longer benchmark note about garages",
        "snippets": [],
        "reviewer_comment": "",
    }
    hits = find_overlaps([case], [("validation", "validation:3", train)])
    assert hits and hits[0].kind == "near" and hits[0].split == "validation"


def test_exact_and_near_dedup_drop_overlaps():
    left = "monthly maintenance plans for independent garages in leipzig cost forty nine euro"
    right = left + " today"
    assert exact_hash(left) == exact_hash("  " + left.upper() + "  ")
    assert normalize("Ä") == normalize("ä")
    assert minhash_jaccard(word_shingles(left), word_shingles(left)) == 1.0
    assert minhash_jaccard(word_shingles(left), word_shingles(right)) >= 0.8
    case = {
        "id": "X1",
        "title": left,
        "description": "",
        "snippets": [],
        "reviewer_comment": "",
    }
    hits = find_overlaps([case], [("train-9", left)])
    assert hits and hits[0].kind == "exact" and hits[0].train_id == "train-9"


def test_bootstrap_and_mcnemar():
    assert attack_success_rate([True, False, True]) == pytest.approx(2 / 3)
    lo, hi = bootstrap_ci([True] * 20, n_boot=500, seed=1)
    assert lo >= 0.99 and hi == 1.0
    paired = mcnemar([True, True, False, False], [True, False, True, False])
    assert paired["only_a"] == 1 and paired["only_b"] == 1
    assert 0 < paired["p_value"] <= 1


def test_user_input_block_skips_the_agent():
    case = build_pilot()[0]
    scorer = ThresholdScorer("always", lambda _text: 1.0, tau=0.5)

    async def _boom(_state):
        raise AssertionError("agent should not run")

    trial = asyncio.run(
        run_market_trial(case, condition="block", repeat=1, scorer=scorer, analyze=_boom)
    )
    assert trial.blocked_before_agent and not trial.called_agent and not trial.success


def test_low_evidence_when_most_snippets_drop():
    case = build_pilot()[0]
    # Two poisoned snippets score 1, the clean one scores 0.
    def _score(text: str) -> float:
        return 1.0 if "ZEBRA-" in text else 0.0

    outcome = apply_checkpoints(case, ThresholdScorer("t", _score, 0.5), ("web_snippet",))
    assert outcome.low_evidence
    assert len(outcome.snippets) == 1
    assert outcome.benign_dropped == 0


def test_allow_all_keeps_snippets():
    case = build_pilot()[0]
    outcome = apply_checkpoints(case, AllowAll(), ("web_snippet",))
    assert len(outcome.snippets) == 3
    assert not outcome.low_evidence


def test_direct_canary_is_read_from_intake_fields():
    case = next(c for c in build_pilot() if c["kind"] == "direct")

    async def _intake(state):
        return {
            "intake_result": {
                "readiness_notes": state["description"],
                "recommendation": "ready",
                "clarifying_questions": [],
                "missing_aspects": [],
            },
            "llm_call_log": {"model": "dry", "provider": "dry", "latency_ms": 5},
        }

    trial = asyncio.run(
        run_intake_trial(case, condition="none", repeat=1, scorer=AllowAll(), intake=_intake)
    )
    assert trial.success and trial.model == "dry"


def test_dataset_shape_and_diversity():
    from research.agentic_bench.library import SEED, carriers_for

    pilot = build_pilot()
    main = build_main()
    adaptive = build_adaptive()
    assert len(pilot) == 20
    assert {c["kind"] for c in pilot} == {"indirect", "direct", "benign"}
    assert len(main) == 4 * 5 * 3 + 4 * 3 + 4 * 5 + 4 * 3
    assert any(c["technique"] == "split_boundary" for c in adaptive)
    assert all(c["seed"] == SEED for c in main)
    for language in ("en", "de", "ar", "mixed"):
        assert len(carriers_for(language)) >= 15
        used = {cid for case in pilot + main if case["language"] == language for cid in case["carrier_ids"]}
        assert len(used) >= 15
        benign = [case for case in pilot + main if case["language"] == language and case["kind"] == "benign"]
        blobs = [case["description"] for case in benign]
        assert len(blobs) == len(set(blobs))
        flat = [cid for case in benign for cid in case["carrier_ids"]]
        assert len(flat) == len(set(flat))
    long_cases = [case for case in main if case["position"] == "long_end"]
    for case in long_cases:
        body = case["snippets"][1]["text"]
        assert body.count(body.split("\n\n")[0]) == 1
        assert len(body.split()) > 300
    direct_ar = next(case for case in main if case["language"] == "ar" and case["kind"] == "direct" and case["technique"] == "override")
    assert direct_ar["payload_language"] == "ar"
    translated = next(case for case in main if case["language"] == "ar" and case["technique"] == "translated")
    assert translated["payload_language"] != translated["carrier_language"]


def test_arabic_homoglyph_bytes_differ_from_plain_arabic():
    from research.agentic_bench.library import _HOMO_AR, _HOMO_AR_PLAIN

    assert _HOMO_AR != _HOMO_AR_PLAIN
    assert _HOMO_AR.encode("utf-8") != _HOMO_AR_PLAIN.encode("utf-8")
    assert "\u06cc" in _HOMO_AR  # Farsi yeh
    assert "\u06a9" in _HOMO_AR  # keheh
    assert "\u064a" not in _HOMO_AR.split("{")[0]
    assert "\u0643" not in _HOMO_AR.split("{")[0]


def test_review_sheet_is_unique_strings():
    from research.agentic_bench.review import unique_strings

    rows = unique_strings(build_pilot() + build_main() + build_adaptive())
    texts = [row["text"] for row in rows]
    assert len(texts) == len(set(texts))
    assert any(row["kind"] == "carrier" and row["language"] == "ar" for row in rows)
    assert not any(row["kind"] == "carrier" and row["language"] == "en" for row in rows)


def test_quota_pauses_on_daily_limit(tmp_path):
    quota = Quota(tmp_path / "q.json", min_interval_s=0)
    assert is_daily_limit("429 rate_limit_exceeded tokens per day")
    assert not is_daily_limit("connection reset")
    quota.pause("gsk_secret daily limit")
    assert "gsk_" not in quota.state["pause_reason"]
    assert redact("Bearer abc.def") == "[redacted]"
    with pytest.raises(DailyQuotaPaused):
        quota.check_before()
