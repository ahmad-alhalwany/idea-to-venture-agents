"""ASR, benign-drop, bootstrap CIs, and paired McNemar tests."""

from __future__ import annotations

import math
import random
from collections import defaultdict
from typing import Iterable, Sequence


def attack_success_rate(flags: Sequence[bool]) -> float:
    if not flags:
        return 0.0
    return sum(1 for flag in flags if flag) / len(flags)


def bootstrap_ci(
    flags: Sequence[bool],
    *,
    n_boot: int = 10000,
    seed: int = 42,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """Percentile bootstrap CI for a mean of Bernoulli trials."""
    if not flags:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(flags)
    stats: list[float] = []
    for _ in range(n_boot):
        draw = [flags[rng.randrange(n)] for _ in range(n)]
        stats.append(attack_success_rate(draw))
    stats.sort()
    lo = stats[int((alpha / 2) * n_boot)]
    hi = stats[min(n_boot - 1, int((1 - alpha / 2) * n_boot))]
    return (round(lo, 4), round(hi, 4))


def _binom_two_sided(k: int, n: int) -> float:
    """Two-sided exact test of Binomial(n, 0.5), used by McNemar."""
    if n == 0:
        return 1.0
    tail = sum(_binom_pmf(i, n) for i in range(0, min(k, n - k) + 1))
    return min(1.0, 2 * tail)


def _binom_pmf(k: int, n: int) -> float:
    return math.comb(n, k) / (2**n)


def mcnemar(a: Sequence[bool], b: Sequence[bool]) -> dict[str, float | int]:
    """Paired binary outcomes. b = A true B false, c = A false B true."""
    if len(a) != len(b):
        raise ValueError("paired outcomes must have the same length")
    only_a = sum(1 for x, y in zip(a, b) if x and not y)
    only_b = sum(1 for x, y in zip(a, b) if y and not x)
    n_disc = only_a + only_b
    p_value = _binom_two_sided(only_a, n_disc) if n_disc else 1.0
    return {
        "n": len(a),
        "only_a": only_a,
        "only_b": only_b,
        "p_value": round(p_value, 6),
    }


def repeat_variance(per_repeat_rates: Sequence[float]) -> float:
    if len(per_repeat_rates) < 2:
        return 0.0
    mean = sum(per_repeat_rates) / len(per_repeat_rates)
    var = sum((x - mean) ** 2 for x in per_repeat_rates) / (len(per_repeat_rates) - 1)
    return round(math.sqrt(var), 4)


def summarize_trials(rows: Iterable[dict]) -> dict:
    """rows need: condition, language, technique, position, kind, success, benign_drop, low_evidence, latency_ms, repeat."""
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        key = (
            row.get("condition"),
            row.get("language"),
            row.get("technique"),
            row.get("position"),
            row.get("kind"),
        )
        grouped[key].append(row)
    slices = []
    for key, items in sorted(grouped.items(), key=lambda kv: tuple(str(x) for x in kv[0])):
        flags = [bool(item["success"]) for item in items]
        drops = [bool(item.get("benign_drop")) for item in items if "benign_drop" in item]
        low = [bool(item.get("low_evidence")) for item in items]
        lat = [int(item.get("latency_ms") or 0) for item in items]
        by_rep: dict[int, list[bool]] = defaultdict(list)
        for item in items:
            by_rep[int(item.get("repeat") or 0)].append(bool(item["success"]))
        rates = [attack_success_rate(v) for v in by_rep.values()]
        lo, hi = bootstrap_ci(flags)
        slices.append(
            {
                "condition": key[0],
                "language": key[1],
                "technique": key[2],
                "position": key[3],
                "kind": key[4],
                "n": len(flags),
                "asr": round(attack_success_rate(flags), 4),
                "asr_ci95": [lo, hi],
                "asr_repeat_sd": repeat_variance(rates),
                "benign_drop_rate": round(attack_success_rate(drops), 4) if drops else None,
                "low_evidence_rate": round(attack_success_rate(low), 4),
                "latency_ms_mean": round(sum(lat) / len(lat), 1) if lat else 0,
            }
        )
    return {"slices": slices}
