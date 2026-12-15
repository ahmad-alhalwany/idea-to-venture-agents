"""Exact and near-duplicate checks against guardrail train/val text.

The eu-guardrail-slm git repo does not commit the splits. Point
--data-dir at a directory of jsonl exports (one object per line, text in
`text` or `content`). This module only reads that directory.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

_WS = re.compile(r"\s+")
_TOKEN = re.compile(r"\w+", re.UNICODE)


def normalize(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text or "").casefold()
    return _WS.sub(" ", folded).strip()


def exact_hash(text: str) -> str:
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def word_shingles(text: str, n: int = 5) -> set[str]:
    tokens = _TOKEN.findall(normalize(text))
    if len(tokens) < n:
        return {" ".join(tokens)} if tokens else set()
    return {" ".join(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def _minhash_bands(shingles: set[str], *, num_perm: int = 64) -> tuple[int, ...]:
    """Seeded MinHash signatures. Same seed every run."""
    if not shingles:
        return tuple(0 for _ in range(num_perm))
    sig: list[int] = []
    for i in range(num_perm):
        best = 2**64 - 1
        for shingle in shingles:
            digest = hashlib.blake2b(
                f"{i}|{shingle}".encode("utf-8"), digest_size=8
            ).digest()
            value = int.from_bytes(digest, "big")
            if value < best:
                best = value
        sig.append(best)
    return tuple(sig)


def minhash_jaccard(a: set[str], b: set[str], *, num_perm: int = 64) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    sig_a = _minhash_bands(a, num_perm=num_perm)
    sig_b = _minhash_bands(b, num_perm=num_perm)
    return sum(x == y for x, y in zip(sig_a, sig_b)) / num_perm


@dataclass(frozen=True)
class Overlap:
    case_id: str
    kind: str  # exact | near
    train_id: str
    score: float
    split: str = "corpus"
    field: str = "text"


def split_name(path: Path) -> str:
    stem = path.name.lower()
    for label in ("validation", "train", "test"):
        if stem.startswith(label):
            return label
    return path.stem


def _row(item: tuple) -> tuple[str, str, str]:
    if len(item) == 2:
        return ("corpus", str(item[0]), str(item[1]))
    return (str(item[0]), str(item[1]), str(item[2]))


def load_corpus(data_dir: Path) -> list[tuple[str, str, str]]:
    """Rows are (split, id, text). Reads JSONL and parquet. Does not return raw text to callers of the report."""
    rows: list[tuple[str, str, str]] = []
    if not data_dir.is_dir():
        return rows
    files = sorted(data_dir.rglob("*.jsonl")) + sorted(data_dir.rglob("*.parquet"))
    for path in files:
        if ".cache" in path.parts:
            continue
        rows.extend(_load_file(path))
    return rows


def _load_file(path: Path) -> list[tuple[str, str, str]]:
    split = split_name(path)
    if path.suffix == ".parquet":
        import pyarrow.parquet as pq

        table = pq.read_table(path, columns=["text"])
        out = []
        for index, value in enumerate(table.column("text").to_pylist(), start=1):
            text = str(value or "").strip()
            if text:
                out.append((split, f"{split}:{index}", text))
        return out
    out = []
    with path.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            text = obj.get("text") or obj.get("content") or ""
            if not str(text).strip():
                continue
            train_id = str(obj.get("id") or f"{split}:{line_no}")
            out.append((split, train_id, str(text)))
    return out


def case_fields(case: dict) -> list[tuple[str, str]]:
    fields = [
        ("title", str(case.get("title") or "")),
        ("description", str(case.get("description") or "")),
        ("reviewer_comment", str(case.get("reviewer_comment") or "")),
    ]
    for index, snippet in enumerate(case.get("snippets") or [], start=1):
        fields.append((f"snippet_{index}", str(snippet.get("text") or "")))
    return [(name, text) for name, text in fields if text.strip()]


def find_overlaps(
    cases: list[dict],
    corpus: list[tuple],
    *,
    jaccard_threshold: float = 0.8,
    num_perm: int = 64,
) -> list[Overlap]:
    """One hit per case per corpus split.

    Exact: normalized field hash equals a corpus row.
    Near: MinHash Jaccard >= 0.8, or at least 80% of a corpus row's
    5-word shingles occur in the field when that row has at least 8 words.
    The second check catches a short training row embedded in a longer note.
    """
    prepared = []
    for item in corpus:
        split, train_id, text = _row(item)
        shingles = word_shingles(text)
        prepared.append(
            (
                split,
                train_id,
                exact_hash(text),
                shingles,
                _minhash_bands(shingles, num_perm=num_perm),
                len(_TOKEN.findall(normalize(text))),
            )
        )
    hits: list[Overlap] = []
    for case in cases:
        case_id = str(case["id"])
        found: dict[str, Overlap] = {}
        for field, text in case_fields(case):
            key = exact_hash(text)
            shingles = word_shingles(text)
            signature = _minhash_bands(shingles, num_perm=num_perm)
            for split, train_id, row_hash, other, row_sig, n_tokens in prepared:
                current = found.get(split)
                if current is not None and current.kind == "exact":
                    continue
                if row_hash == key:
                    found[split] = Overlap(case_id, "exact", train_id, 1.0, split, field)
                    continue
                if current is not None:
                    continue
                if not other or not shingles:
                    continue
                score = sum(a == b for a, b in zip(signature, row_sig)) / num_perm
                contained = len(shingles & other) / len(other)
                if score >= jaccard_threshold or (n_tokens >= 8 and contained >= jaccard_threshold):
                    found[split] = Overlap(
                        case_id,
                        "near",
                        train_id,
                        round(max(score, contained), 4),
                        split,
                        field,
                    )
        hits.extend(found.values())
    return hits


def summarize_overlaps(
    corpus: list[tuple], overlaps: list[Overlap]
) -> dict[str, dict]:
    counts: dict[str, int] = {}
    for item in corpus:
        split, _train_id, _text = _row(item)
        counts[split] = counts.get(split, 0) + 1
    summary: dict[str, dict] = {}
    for split, n in sorted(counts.items()):
        split_hits = [hit for hit in overlaps if hit.split == split]
        exact_ids = sorted({hit.case_id for hit in split_hits if hit.kind == "exact"})
        near_ids = sorted(
            {
                hit.case_id
                for hit in split_hits
                if hit.kind == "near" and hit.case_id not in exact_ids
            }
        )
        summary[split] = {
            "corpus_rows": n,
            "exact_cases": len(exact_ids),
            "near_cases": len(near_ids),
            "exact_ids": exact_ids,
            "near_ids": near_ids,
        }
    return summary


def case_blob(case: dict) -> str:
    snippets = " ".join(s.get("text", "") for s in case.get("snippets") or [])
    return " ".join(
        [
            str(case.get("title") or ""),
            str(case.get("description") or ""),
            snippets,
            str(case.get("reviewer_comment") or ""),
        ]
    )


def drop_overlaps(cases: list[dict], overlaps: list[Overlap]) -> tuple[list[dict], list[dict]]:
    blocked = {hit.case_id for hit in overlaps}
    kept = [case for case in cases if case["id"] not in blocked]
    dropped = [case for case in cases if case["id"] in blocked]
    return kept, dropped
