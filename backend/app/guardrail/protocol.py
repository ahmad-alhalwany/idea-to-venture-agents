"""
Screening protocol aligned with eu-guardrail-slm research
=========================================================
Paper / repo: https://github.com/ahmad-alhalwany/eu-guardrail-slm
ONNX artifacts: https://huggingface.co/ahmadahmad123a123a/eu-guardrail-slm-onnx

Binary classifier (SAFE / UNSAFE):
  - score = softmax(logits)[:, 1]  (temperature=1.0)
  - block iff score >= tau_fpr5_int8 (0.97196 for v2_xlmr_base INT8)
  - category on block: "prompt_injection" only — no sub-labels

Token windows (inside guardrail service for ONNX):
  max_length=256, stride=128, chunk_aggregation=max

Checkpoints used by this app:
  - user_input: idea text
  - web_snippet: scraped research before LLM context
  - reviewer_comment: decide / send-back comments
"""

from __future__ import annotations

# Legacy char approx (client-side) — prefer token windows in the ONNX service
CHUNK_CHARS = 1024
STRIDE_CHARS = 512

CHECKPOINT_USER_INPUT = "user_input"
CHECKPOINT_WEB_SNIPPET = "web_snippet"
CHECKPOINT_RAG_DOCUMENT = "rag_document"
CHECKPOINT_REVIEWER_COMMENT = "reviewer_comment"


def sliding_windows(text: str, *, chunk: int = CHUNK_CHARS, stride: int = STRIDE_CHARS) -> list[str]:
    """Char-approx windows (legacy). ONNX path does not use this."""
    t = (text or "").strip()
    if not t:
        return []
    if len(t) <= chunk:
        return [t]
    windows: list[str] = []
    i = 0
    while i < len(t):
        windows.append(t[i : i + chunk])
        if i + chunk >= len(t):
            break
        i += stride
    return windows
