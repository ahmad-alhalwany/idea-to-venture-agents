# Idea-to-Venture

Multi-agent venture pipeline (FastAPI, LangGraph, Postgres, Next.js) with a public demo and a separate prompt-injection guardrail.

## Research

The live demo calls [eu-guardrail-slm](https://github.com/ahmad-alhalwany/eu-guardrail-slm). Weights are [ahmadahmad123a123a/eu-guardrail-slm-onnx](https://huggingface.co/ahmadahmad123a123a/eu-guardrail-slm-onnx) on a Hugging Face Space.

What runs live: a binary **SAFE / UNSAFE** prompt-injection classifier, ONNX INT8 (`v2_xlmr_base`), with `tau_fpr5` recalibrated for INT8 (`0.97196`). Checkpoints are user input, web snippets, and reviewer comments.

What it does not do: no PII detection, no sub-categories. Each screen is stored as an HMAC-SHA256 (`text_hash`, scheme `hmac-sha256`, server key `GUARDRAIL_HASH_KEY`), verdict, score, tau, variant, language tag, latency, and mode — never the raw text. Rows written before that switch stay plain SHA-256 (`text_hash_scheme=sha256`).

Language (`en` / `de` / `ar` / `mixed` / `unknown`) is auto-detected with py3langid. That tag is a heuristic and may misclassify short texts. Uncertain text is stored as `unknown`, not English.

Paper aggregates: `python -m scripts.export_guardrail_stats` from `backend/` (CSV + Markdown). Seeded examples and the demo owner accounts are excluded; use `--since` / `--until` to drop your own test window.
