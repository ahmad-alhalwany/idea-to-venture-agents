"""Simple character-window chunking for KB documents."""

from __future__ import annotations


def chunk_text(text: str, *, chunk_size: int = 700, overlap: int = 100) -> list[str]:
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        # prefer break on paragraph / sentence
        window = text[start:end]
        if end < len(text):
            for sep in ("\n\n", "\n", ". "):
                pos = window.rfind(sep)
                if pos > chunk_size // 3:
                    end = start + pos + len(sep)
                    window = text[start:end]
                    break
        chunks.append(window.strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [c for c in chunks if c]
