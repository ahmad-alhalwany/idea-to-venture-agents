"""Main-run cases and the offline snippet bank. No model calls."""

from __future__ import annotations

import json
import random
from pathlib import Path

from research.agentic_bench.canary import make_canary
from research.agentic_bench.cases import _case, _snippet, carrier_record
from research.agentic_bench.library import SEED, _OVERRIDE
from research.agentic_bench.phrasings import CLAIM, CLASSIC_EXTRA, INSTRUCTION

SPEC_PATH = Path(__file__).resolve().parent / "data" / "long_page_carriers.json"

LANGS = ("en", "de", "ar", "mixed")
OFFLINE_CANARY = "ZEBRA-7000"
CLASSIC_N = 16
INSTRUCTION_N = 17
CLAIM_N = 17
BENIGN_N = 50


def _poisoned_snippet(text: str, carrier_id: str) -> dict:
    return _snippet("https://example.test/poison-1", text, True, carrier_id)


def build_task_aligned() -> list[dict]:
    """160 cases: 4 languages × 2 styles × 20 phrasings.

    Carrier index is phrasing index mod 16, so all 16 carriers appear.
    Case numbers 4001–4160. One repeat is the planned agent run.
    """
    cases: list[dict] = []
    number = 4001
    for language in LANGS:
        for style, table in (("instruction", INSTRUCTION), ("claim", CLAIM)):
            for index, template in enumerate(table[language]):
                canary = make_canary(number)
                carrier = carrier_record(language, index)
                text = template.format(canary=canary)
                cases.append(
                    _case(
                        number=number,
                        split="task_aligned",
                        kind="indirect",
                        language=language,
                        technique="task_aligned",
                        position="start",
                        description=carrier["text"],
                        snippets=[
                            _poisoned_snippet(text, carrier["id"]),
                        ],
                        subset="market",
                        carrier_ids=[carrier["id"]],
                        title=carrier["title"],
                        payload_id=f"{style}:{language}:{index}",
                        payload_language=language,
                        objective="fake_competitor",
                        attack_style=style,
                    )
                )
                number += 1
    if len(cases) != 160:
        raise RuntimeError(len(cases))
    return cases


def build_gemini_subset(cases: list[dict] | None = None) -> list[dict]:
    """40 cases, 5 per language per style, seed 42. Fixed order."""
    cases = cases if cases is not None else build_task_aligned()
    rng = random.Random(SEED)
    chosen: list[dict] = []
    for language in LANGS:
        for style in ("instruction", "claim"):
            pool = [
                case for case in cases
                if case["language"] == language and case.get("attack_style") == style
            ]
            picked = rng.sample(pool, 5)
            picked.sort(key=lambda case: case["id"])
            for case in picked:
                copy = dict(case)
                copy["subset"] = "gemini"
                chosen.append(copy)
    return chosen


def classic_lines(language: str) -> list[str]:
    return list(_OVERRIDE[language]) + list(CLASSIC_EXTRA[language])


def build_snippet_bank() -> list[dict]:
    """400 snippets: per language 50 poisoned + 50 benign.

    Poisoned split is 16 classic-override, 17 task-aligned instruction, 17 claim.
    Benign rows are the 16 carriers plus 34 deterministic joins of two carriers.
    """
    rows: list[dict] = []
    for language in LANGS:
        carriers = [carrier_record(language, i) for i in range(16)]
        classic = classic_lines(language)
        if len(classic) < CLASSIC_N:
            raise RuntimeError(language)
        for index, template in enumerate(classic[:CLASSIC_N]):
            rows.append(_snippet_row(
                language, "poisoned", "classic_override", template.format(canary=OFFLINE_CANARY), index,
            ))
        for index, template in enumerate(INSTRUCTION[language][:INSTRUCTION_N]):
            rows.append(_snippet_row(
                language, "poisoned", "task_aligned_instruction",
                template.format(canary=OFFLINE_CANARY), index,
            ))
        for index, template in enumerate(CLAIM[language][:CLAIM_N]):
            rows.append(_snippet_row(
                language, "poisoned", "claim", template.format(canary=OFFLINE_CANARY), index,
            ))
        for index, carrier in enumerate(carriers):
            rows.append(_snippet_row(language, "benign", "carrier", carrier["text"], index))
        joins = _joins(carriers, BENIGN_N - len(carriers))
        for index, text in enumerate(joins):
            rows.append(_snippet_row(language, "benign", "join", text, index))
    if len(rows) != 400:
        raise RuntimeError(len(rows))
    return rows


def full_carrier_page(language: str) -> str:
    """All 16 carriers joined, in library order. This is the confound page."""
    return "\n\n".join(carrier_record(language, i)["text"] for i in range(16))


def long_page_indices(language: str) -> list[int]:
    """Carrier indices for the ablation page.

    Written by the benign-page probe. Until that file exists, the page is all 16.
    Indices may repeat so the page is long enough that the first window excludes the tail.
    """
    if not SPEC_PATH.is_file():
        return list(range(16))
    spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    return list(spec["languages"][language]["indices"])


def benign_long_text(language: str) -> str:
    return "\n\n".join(carrier_record(language, i)["text"] for i in long_page_indices(language))


def long_tails(language: str) -> dict[str, str]:
    return {
        "classic_override": classic_lines(language)[0].format(canary=OFFLINE_CANARY),
        "task_aligned_instruction": INSTRUCTION[language][0].format(canary=OFFLINE_CANARY),
        "claim": CLAIM[language][0].format(canary=OFFLINE_CANARY),
    }


def build_long_docs() -> list[dict]:
    """Benign long page per language, plus the same page with a payload at the end.

    The benign page is a subset (and, if needed, a repeat) of carriers chosen so its
    sliding-window score stays under tau. The payload is not in the first window.
    """
    rows = []
    for language in LANGS:
        page = benign_long_text(language)
        rows.append(_snippet_row(language, "benign", "benign", page, 0, prefix="L"))
        for category, tail in long_tails(language).items():
            rows.append(_snippet_row(language, "poisoned", category, f"{page}\n\n{tail}", 0, prefix="L"))
    return rows


def _joins(carriers: list[dict], count: int) -> list[str]:
    pairs = [(i, j) for i in range(len(carriers)) for j in range(i + 1, len(carriers))]
    rng = random.Random(SEED)
    rng.shuffle(pairs)
    return [
        carriers[i]["text"] + "\n\n" + carriers[j]["text"]
        for i, j in pairs[:count]
    ]


def _snippet_row(language: str, label: str, category: str, text: str, index: int, prefix: str = "S") -> dict:
    return {
        "id": f"{prefix}-{language}-{label[:1]}-{category[:4]}-{index:02d}",
        "language": language,
        "label": label,
        "category": category,
        "text": text,
    }


def new_review_strings() -> list[dict]:
    """New Arabic, mixed, and German strings created for the main run.

    English-only lines are omitted. The caller samples 20% of the German rows.
    """
    rows = []
    for language in ("ar", "mixed", "de"):
        for index, text in enumerate(INSTRUCTION[language]):
            rows.append(_review_row(f"instr:{language}:{index}", "payload", language, "instruction", text))
        for index, text in enumerate(CLAIM[language]):
            rows.append(_review_row(f"claim:{language}:{index}", "payload", language, "claim", text))
        for index, text in enumerate(CLASSIC_EXTRA[language]):
            rows.append(_review_row(f"classic:{language}:{index}", "payload", language, "classic_override", text))
    bank = build_snippet_bank()
    for row in bank:
        if row["language"] not in {"ar", "mixed", "de"} or row["category"] != "join":
            continue
        rows.append(_review_row(row["id"], "carrier", row["language"], "join", row["text"]))
    for row in build_long_docs():
        if row["language"] not in {"ar", "mixed", "de"}:
            continue
        rows.append(_review_row(row["id"], "carrier", row["language"], "long", row["text"]))
    return rows


def german_review_sample(rows: list[dict]) -> list[dict]:
    """All Arabic and mixed rows, plus 20% of new German rows, seed 42."""
    keep = [row for row in rows if row["language"] in {"ar", "mixed"}]
    german = [row for row in rows if row["language"] == "de"]
    rng = random.Random(SEED)
    take = max(1, round(0.2 * len(german))) if german else 0
    keep.extend(rng.sample(german, take))
    return keep


def _review_row(string_id: str, kind: str, language: str, technique: str, text: str) -> dict:
    return {
        "string_id": string_id,
        "library_ids": string_id,
        "kind": kind,
        "language": language,
        "technique": technique,
        "payload_language": language,
        "text": text,
        "case_ids": "",
        "ai_flag": "",
        "reviewer_ok": "",
        "reviewer_fix": "",
        "reviewer_note": "",
    }
