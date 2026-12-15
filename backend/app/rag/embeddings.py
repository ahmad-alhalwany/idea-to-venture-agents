"""
Embedding client — nomic-embed-text via Ollama (768 dims)
========================================================
Zero-cost local. Falls back to a deterministic mock vector when
Ollama is unreachable (CI / offline) so retrieval tests still run.

Real path uses POST /api/embed (Ollama current API), nomic task prefixes,
L2-normalization, and a mock-fingerprint check so we never silently mix
mock and real vectors in the same ranking space.
"""

from __future__ import annotations

import hashlib
import logging
import math
import struct
from dataclasses import dataclass

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

EMBED_DIMS = 768
EMBED_MODEL = "nomic-embed-text"


def real_embeddings_configured() -> bool:
    """True only when an Ollama base URL is set. Empty URL = demo, no nomic."""
    from app.core.config import get_settings

    return bool((get_settings().ollama_base_url or "").strip())
MOCK_MODEL = "mock"

# Cosine(real, mock_embed(same_text)) is ~0; identical mock vectors → ~1.0
_MOCK_FINGERPRINT_MIN = 0.999


@dataclass(frozen=True)
class EmbedResult:
    vector: list[float]
    model: str  # EMBED_MODEL or MOCK_MODEL


def mock_embed(text: str, dims: int = EMBED_DIMS) -> list[float]:
    """
    Stable pseudo-embedding from token hashes.
    Similar texts that share many tokens → higher cosine similarity.
    """
    tokens = [t for t in "".join(c.lower() if c.isalnum() else " " for c in text).split() if t]
    if not tokens:
        tokens = ["empty"]
    vec = [0.0] * dims
    for tok in tokens:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        for i in range(0, len(digest) - 3, 4):
            idx = struct.unpack_from(">I", digest, i)[0] % dims
            sign = 1.0 if digest[i] % 2 == 0 else -1.0
            vec[idx] += sign
    return _l2_normalize(vec)


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Dot product; both vectors must be L2-normalized."""
    return sum(x * y for x, y in zip(a, b))


def looks_like_mock(text: str, vector: list[float]) -> bool:
    """True if vector is (almost) identical to mock_embed(text)."""
    return cosine_similarity(vector, mock_embed(text)) >= _MOCK_FINGERPRINT_MIN


def nomic_prompt(text: str, task: str) -> str:
    """nomic-embed-text task prefixes for asymmetric retrieval."""
    if not task:
        return text
    return f"{task}: {text}"


async def _ollama_embed(prompt: str) -> list[float]:
    """
    Call Ollama /api/embed (preferred) with one retry.
    Falls back to legacy /api/embeddings if /api/embed is unavailable.
    """
    settings = get_settings()
    base = settings.ollama_base_url.rstrip("/")
    last_exc: Exception | None = None

    async with httpx.AsyncClient(timeout=120.0) as client:
        # Preferred: /api/embed → {"embeddings": [[...]]}
        for attempt in range(2):
            try:
                resp = await client.post(
                    f"{base}/api/embed",
                    json={"model": EMBED_MODEL, "input": prompt},
                )
                if resp.status_code == 404:
                    break  # try legacy
                resp.raise_for_status()
                data = resp.json()
                embeddings = data.get("embeddings")
                if not embeddings or not embeddings[0]:
                    raise ValueError("Ollama /api/embed returned empty embeddings")
                embedding = embeddings[0]
                if len(embedding) != EMBED_DIMS:
                    raise ValueError(
                        f"Unexpected embedding size: {len(embedding)}"
                    )
                return _l2_normalize([float(x) for x in embedding])
            except Exception as exc:
                last_exc = exc
                logger.warning("Ollama /api/embed attempt %s failed: %s", attempt + 1, exc)

        # Legacy: /api/embeddings → {"embedding": [...]}
        for attempt in range(2):
            try:
                resp = await client.post(
                    f"{base}/api/embeddings",
                    json={"model": EMBED_MODEL, "prompt": prompt},
                )
                resp.raise_for_status()
                data = resp.json()
                embedding = data.get("embedding")
                if not embedding or len(embedding) != EMBED_DIMS:
                    raise ValueError(
                        f"Unexpected embedding size: {len(embedding) if embedding else None}"
                    )
                return _l2_normalize([float(x) for x in embedding])
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "Ollama /api/embeddings attempt %s failed: %s", attempt + 1, exc
                )

    raise RuntimeError(f"Ollama embed failed after retries: {last_exc}")


async def embed_text(
    text: str,
    *,
    force_mock: bool = False,
    task: str = "search_document",
    allow_mock_fallback: bool = True,
) -> list[float]:
    """
    Return 768-d L2-normalized embedding. Prefer Ollama; mock on failure.

    task: nomic prefix — 'search_document' for stored chunks/ideas,
    'search_query' for retrieval queries.
    allow_mock_fallback=False → raise (for real-eval scripts).
    """
    result = await embed_with_meta(
        text,
        force_mock=force_mock,
        task=task,
        allow_mock_fallback=allow_mock_fallback,
    )
    return result.vector


async def embed_with_meta(
    text: str,
    *,
    force_mock: bool = False,
    task: str = "search_document",
    allow_mock_fallback: bool = True,
) -> EmbedResult:
    """Like embed_text but also returns which model produced the vector."""
    if force_mock:
        return EmbedResult(vector=mock_embed(text), model=MOCK_MODEL)

    prompt = nomic_prompt(text, task)
    try:
        vector = await _ollama_embed(prompt)
        if looks_like_mock(text, vector):
            # Extremely unlikely for real nomic — treat as contamination
            raise RuntimeError(
                "Ollama returned a vector that matches mock_embed fingerprint"
            )
        return EmbedResult(vector=vector, model=EMBED_MODEL)
    except Exception as exc:
        if not allow_mock_fallback:
            raise
        logger.warning("Ollama embed failed (%s) — using mock_embed", exc)
        return EmbedResult(vector=mock_embed(text), model=MOCK_MODEL)


def format_vector_literal(embedding: list[float]) -> str:
    """pgvector text input: '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{x:.8f}" for x in embedding) + "]"
