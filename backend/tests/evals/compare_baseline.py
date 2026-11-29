"""
Compare latest eval archive metrics against a committed baseline.

Usage (from backend/):
  python -m tests.evals.compare_baseline
  python -m tests.evals.compare_baseline --baseline tests/evals/baselines/mock_baseline.json
  python -m tests.evals.compare_baseline --current tests/evals/results/foo.json

Exit code 0 = OK, 1 = regression (or missing files).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tests.evals.metrics import DEFAULT_THRESHOLDS, build_metrics, compare_metrics

EVALS_DIR = Path(__file__).resolve().parent
RESULTS_DIR = EVALS_DIR / "results"
DEFAULT_BASELINE = EVALS_DIR / "baselines" / "mock_baseline.json"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_current(explicit: Path | None) -> Path:
    if explicit:
        return explicit
    latest_ptr = RESULTS_DIR / "latest.json"
    if not latest_ptr.exists():
        raise FileNotFoundError(
            f"No {latest_ptr}. Run: pytest tests/evals -m eval"
        )
    ptr = _load_json(latest_ptr)
    name = ptr.get("path")
    if not name:
        raise FileNotFoundError("latest.json missing 'path' field")
    path = RESULTS_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"Archive listed in latest.json not found: {path}")
    return path


def _metrics_from_archive(archive: dict) -> dict:
    if "metrics" in archive and archive["metrics"]:
        return archive["metrics"]
    return build_metrics(
        archive.get("tests") or [],
        has_real_llm=bool(archive.get("has_real_llm")),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Eval regression gate vs baseline")
    parser.add_argument(
        "--baseline",
        type=Path,
        default=DEFAULT_BASELINE,
        help=f"Baseline JSON (default: {DEFAULT_BASELINE})",
    )
    parser.add_argument(
        "--current",
        type=Path,
        default=None,
        help="Current archive JSON (default: results pointed by latest.json)",
    )
    parser.add_argument(
        "--schema-drop",
        type=float,
        default=DEFAULT_THRESHOLDS["schema_pass_rate"],
        help="Max allowed drop in schema_pass_rate (default 0.0)",
    )
    parser.add_argument(
        "--quality-drop",
        type=float,
        default=DEFAULT_THRESHOLDS["quality_pass_rate"],
        help="Max allowed drop in quality_pass_rate (default 0.10)",
    )
    parser.add_argument(
        "--ordering-drop",
        type=float,
        default=DEFAULT_THRESHOLDS["ordering_pass_rate"],
        help="Max allowed drop in ordering_pass_rate (default 0.0)",
    )
    args = parser.parse_args(argv)

    try:
        current_path = _resolve_current(args.current)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if not args.baseline.exists():
        print(
            f"ERROR: baseline not found: {args.baseline}\n"
            f"Create one with: python -m tests.evals.update_baseline",
            file=sys.stderr,
        )
        return 1

    current_archive = _load_json(current_path)
    baseline_doc = _load_json(args.baseline)

    current_metrics = _metrics_from_archive(current_archive)
    baseline_metrics = baseline_doc.get("metrics") or _metrics_from_archive(baseline_doc)

    thresholds = {
        "schema_pass_rate": args.schema_drop,
        "quality_pass_rate": args.quality_drop,
        "ordering_pass_rate": args.ordering_drop,
    }
    ok, messages = compare_metrics(current_metrics, baseline_metrics, thresholds)

    print(f"Baseline: {args.baseline}")
    print(f"Current:  {current_path}")
    print(f"Mode:     baseline={baseline_metrics.get('mode')} current={current_metrics.get('mode')}")
    print(f"Overall:  {json.dumps(current_metrics.get('overall'), ensure_ascii=False)}")

    if messages:
        print("---")
        for m in messages:
            print(m)

    if ok:
        print("OK: no eval regressions beyond thresholds")
        return 0

    print("FAIL: eval regression detected", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
