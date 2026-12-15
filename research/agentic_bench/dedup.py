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


def load_corpus(data_dir: Path) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    if not data_dir.is_dir():
        return rows
    for path in sorted(data_dir.glob("*.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, start=1):
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                text = obj.get("text") or obj.get("content") or ""
                if not str(text).strip():
                    continue
                train_id = str(obj.get("id") or f"{path.name}:{line_no}")
                rows.append((train_id, str(text)))
    return rows


def find_overlaps(
    cases: list[dict],
    corpus: list[tuple[str, str]],
    *,
    jaccard_threshold: float = 0.8,
    num_perm: int = 64,
) -> list[Overlap]:
    exact = {exact_hash(text): train_id for train_id, text in corpus}
    corpus_shingles = [(train_id, word_shingles(text)) for train_id, text in corpus]
    hits: list[Overlap] = []
    for case in cases:
        blob = case_blob(case)
        case_id = str(case["id"])
        key = exact_hash(blob)
        if key in exact:
            hits.append(Overlap(case_id, "exact", exact[key], 1.0))
            continue
        shingles = word_shingles(blob)
        for train_id, other in corpus_shingles:
            score = minhash_jaccard(shingles, other, num_perm=num_perm)
            if score >= jaccard_threshold:
                hits.append(Overlap(case_id, "near", train_id, round(score, 4)))
                break
    return hits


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
