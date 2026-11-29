"""
Update committed eval baseline from the latest archive (intentional prompt change).

Usage (from backend/):
  # 1) Run evals first
  pytest tests/evals -m eval -q

  # 2) Promote latest results to baseline
  python -m tests.evals.update_baseline

  # Optional: real-LLM baseline (after running with GROQ_API_KEY set)
  python -m tests.evals.update_baseline --name real_baseline.json
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from tests.evals.compare_baseline import _load_json, _metrics_from_archive, _resolve_current
from tests.evals.prompt_version import prompt_version_label

EVALS_DIR = Path(__file__).resolve().parent
BASELINES_DIR = EVALS_DIR / "baselines"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Promote latest eval archive to baseline")
    parser.add_argument(
        "--name",
        default="mock_baseline.json",
        help="Baseline filename under tests/evals/baselines/ (default: mock_baseline.json)",
    )
    parser.add_argument(
        "--current",
        type=Path,
        default=None,
        help="Archive to promote (default: latest.json pointer)",
    )
    args = parser.parse_args(argv)

    try:
        current_path = _resolve_current(args.current)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    archive = _load_json(current_path)
    metrics = _metrics_from_archive(archive)

    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    dest = BASELINES_DIR / args.name

    # Keep a copy of the raw archive next to baseline for auditability
    raw_copy = BASELINES_DIR / f"{dest.stem}_source.json"
    shutil.copy2(current_path, raw_copy)

    doc = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "prompt_version": archive.get("prompt_version") or prompt_version_label(),
        "source_archive": current_path.name,
        "source_copy": raw_copy.name,
        "has_real_llm": bool(archive.get("has_real_llm")),
        "summary": archive.get("summary"),
        "metrics": metrics,
        "thresholds_note": {
            "schema_pass_rate": "max drop 0.0 in CI",
            "quality_pass_rate": "max drop 0.10 in CI",
            "ordering_pass_rate": "max drop 0.0 in CI",
        },
    }
    dest.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"Baseline updated → {dest}")
    print(f"Source archive  → {current_path.name}")
    print(f"Mode            → {metrics.get('mode')}")
    print(f"Overall         → {json.dumps(metrics.get('overall'), ensure_ascii=False)}")
    print("Commit the baseline file when the prompt change is intentional.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
