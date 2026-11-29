"""
Embedding client — nomic-embed-text via Ollama (768 dims)
========================================================
Zero-cost local. Falls back to a deterministic mock vector when
Ollama is unreachable (CI / offline) so retrieval tests still run.
"""

from __future__ import annotations

import hashlib
import logging
import math
import struct

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

EMBED_DIMS = 768
EMBED_MODEL = "nomic-embed-text"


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
        # map 32 bytes → several dims
        for i in range(0, len(digest) - 3, 4):
            idx = struct.unpack_from(">I", digest, i)[0] % dims
            sign = 1.0 if digest[i] % 2 == 0 else -1.0
            vec[idx] += sign
    # L2 normalize
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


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
    if force_mock:
        return mock_embed(text)

    settings = get_settings()
    url = f"{settings.ollama_base_url.rstrip('/')}/api/embeddings"
    prompt = f"{task}: {text}" if task else text
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                url,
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
        if not allow_mock_fallback:
            raise
        logger.warning("Ollama embed failed (%s) — using mock_embed", exc)
        return mock_embed(text)


def format_vector_literal(embedding: list[float]) -> str:
    """pgvector text input: '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{x:.8f}" for x in embedding) + "]"
