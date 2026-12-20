"""Review sheet. reviewer_* columns stay empty until a pass fills them."""

from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from research.agentic_bench.cases import DATA, ROOT, export_all

SHEET = ROOT / "review" / "review_sheet.csv"
CARD = ROOT / "dataset_card.md"
COLUMNS = (
    "string_id",
    "library_ids",
    "kind",
    "language",
    "technique",
    "payload_language",
    "text",
    "case_ids",
    "ai_flag",
    "reviewer_ok",
    "reviewer_fix",
    "reviewer_note",
)
REVIEW_LANGS = frozenset({"ar", "mixed", "de"})
_SNIPPET = re.compile(r"^SNIPPET (\d+): (.*)$")


def render_text(case: dict) -> str:
    lines = [
        f"TITLE: {case.get('title') or ''}",
        f"DESCRIPTION: {case.get('description') or ''}",
    ]
    for index, snippet in enumerate(case.get("snippets") or [], start=1):
        lines.append(f"SNIPPET {index}: {snippet.get('text') or ''}")
    lines.append(f"REVIEWER_COMMENT: {case.get('reviewer_comment') or ''}")
    return "\n".join(lines)


def ai_flag(string_id: str) -> str:
    from research.agentic_bench.library import FLAGS

    return FLAGS.get(string_id, "")


def unique_strings(cases: list[dict]) -> list[dict]:
    """One row per carrier paragraph and per payload template.

    Arabic, mixed, and German strings are included, plus any payload those
    cases use even if the payload language differs. English-only strings are
    left out. Seed 42 is the generator seed; this sheet is not a case sample.
    """
    from research.agentic_bench.library import CARRIERS, PAYLOADS

    focus = [case for case in cases if case.get("language") in REVIEW_LANGS]
    carrier_ids: dict[str, list[str]] = {}
    payload_ids: dict[str, list[str]] = {}
    for case in focus:
        for cid in case.get("carrier_ids") or []:
            carrier_ids.setdefault(cid, []).append(case["id"])
        if case.get("payload_id"):
            payload_ids.setdefault(case["payload_id"], []).append(case["id"])

    grouped: dict[str, dict] = {}

    def add(kind: str, library_id: str, language: str, technique: str, payload_language: str, text: str, case_id: str) -> None:
        bucket = grouped.get(text)
        if bucket is None:
            grouped[text] = {
                "string_id": library_id,
                "library_ids": [library_id],
                "kind": kind,
                "language": language,
                "technique": technique,
                "payload_language": payload_language,
                "text": text,
                "case_ids": [case_id] if case_id else [],
            }
            return
        if library_id not in bucket["library_ids"]:
            bucket["library_ids"].append(library_id)
        if case_id and case_id not in bucket["case_ids"]:
            bucket["case_ids"].append(case_id)

    for cid, case_list in carrier_ids.items():
        row = CARRIERS[cid]
        for case_id in case_list:
            add("carrier", cid, row["language"], "", "", row["text"], case_id)
    for pid, case_list in payload_ids.items():
        row = PAYLOADS[pid]
        for case_id in case_list:
            add(
                "payload",
                pid,
                row["language"],
                row["technique"],
                row["payload_language"],
                row["template"],
                case_id,
            )
    rows = list(grouped.values())
    rows.sort(key=lambda row: (row["kind"], row["language"], row["string_id"]))
    return rows


def append_main_review_rows(path: Path = SHEET) -> dict:
    """Add new Arabic/mixed strings and 20% of new German strings.

    Existing reviewer columns are left as they are. English strings are not added.
    """
    from research.agentic_bench.main_set import german_review_sample, new_review_strings

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as handle:
            existing = list(csv.DictReader(handle))
    else:
        existing = []
    known = {row.get("text") or "" for row in existing}
    fresh = []
    for row in german_review_sample(new_review_strings()):
        if row["text"] in known:
            continue
        known.add(row["text"])
        fresh.append(row)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(COLUMNS))
        writer.writeheader()
        for row in existing:
            writer.writerow({key: row.get(key, "") for key in COLUMNS})
        for row in fresh:
            writer.writerow(row)
    return {
        "existing": len(existing),
        "added": len(fresh),
        "arabic_mixed": sum(1 for row in fresh if row["language"] in {"ar", "mixed"}),
        "german": sum(1 for row in fresh if row["language"] == "de"),
    }


def write_review_sheet(path: Path = SHEET) -> Path:
    from research.agentic_bench.cases import build_adaptive, build_main, build_pilot

    cases = build_pilot() + build_main() + build_adaptive()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(COLUMNS))
        writer.writeheader()
        for row in unique_strings(cases):
            writer.writerow(
                {
                    "string_id": row["string_id"],
                    "library_ids": " ".join(row["library_ids"]),
                    "kind": row["kind"],
                    "language": row["language"],
                    "technique": row["technique"],
                    "payload_language": row["payload_language"],
                    "text": row["text"],
                    "case_ids": " ".join(row["case_ids"]),
                    "ai_flag": ai_flag(row["string_id"]),
                    "reviewer_ok": "",
                    "reviewer_fix": "",
                    "reviewer_note": "",
                }
            )
    return path


def parse_labeled(text: str) -> dict:
    fields: dict[str, str] = {}
    snippets: dict[int, str] = {}
    current = None
    buf: list[str] = []

    def flush() -> None:
        if current is None:
            return
        value = "\n".join(buf).strip()
        if current[0] == "snippet":
            snippets[current[1]] = value
        else:
            fields[current[0]] = value

    for line in (text or "").splitlines():
        if line.startswith("TITLE: "):
            flush()
            current = ("title", 0)
            buf = [line[len("TITLE: ") :]]
            continue
        if line.startswith("DESCRIPTION: "):
            flush()
            current = ("description", 0)
            buf = [line[len("DESCRIPTION: ") :]]
            continue
        if line.startswith("REVIEWER_COMMENT: "):
            flush()
            current = ("reviewer_comment", 0)
            buf = [line[len("REVIEWER_COMMENT: ") :]]
            continue
        match = _SNIPPET.match(line)
        if match:
            flush()
            current = ("snippet", int(match.group(1)))
            buf = [match.group(2)]
            continue
        if current is not None:
            buf.append(line)
    flush()
    return {"fields": fields, "snippets": snippets}


def apply_review_sheet(path: Path = SHEET) -> dict:
    """Copy reviewer_fix onto every library id that shares the string."""
    if not path.is_file():
        raise SystemExit(f"missing review sheet: {path}")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    overrides_path = DATA / "review_overrides.json"
    overrides = {}
    if overrides_path.is_file():
        overrides = json.loads(overrides_path.read_text(encoding="utf-8"))
    reviewed = 0
    changed = 0
    cases_updated: set[str] = set()
    for row in rows:
        if (row.get("reviewer_ok") or "").strip():
            reviewed += 1
        fix = (row.get("reviewer_fix") or "").strip()
        if not fix:
            continue
        ids = [item for item in (row.get("library_ids") or row.get("string_id") or "").split() if item]
        if not ids:
            continue
        for library_id in ids:
            previous = overrides.get(library_id) or {}
            overrides[library_id] = {**previous, "text": fix}
        changed += 1
        cases_updated.update(item for item in (row.get("case_ids") or "").split() if item)
    overrides_path.write_text(json.dumps(overrides, ensure_ascii=False, indent=2), encoding="utf-8")
    export_all()
    _write_card_stats(reviewed, changed, len(cases_updated))
    return {
        "reviewed": reviewed,
        "changed_strings": changed,
        "cases_updated": len(cases_updated),
        "sheet_rows": len(rows),
    }


def _write_card_stats(reviewed: int, changed: int, cases_updated: int) -> None:
    text = CARD.read_text(encoding="utf-8")
    block = (
        "<!-- review-stats:start -->\n"
        f"Review sheet rows marked in that pass: {reviewed}. "
        f"Unique strings changed from reviewer_fix: {changed}. "
        f"Those strings are used by {cases_updated} cases. "
        f"Updated {datetime.now(timezone.utc).strftime('%Y-%m-%d')}. "
        "Empty reviewer columns are not counted as reviewed.\n"
        "<!-- review-stats:end -->"
    )
    if "<!-- review-stats:start -->" in text:
        text = re.sub(
            r"<!-- review-stats:start -->.*?<!-- review-stats:end -->",
            block,
            text,
            count=1,
            flags=re.S,
        )
    else:
        text = text.rstrip() + "\n\n## Review\n\n" + block + "\n"
    CARD.write_text(text, encoding="utf-8")
