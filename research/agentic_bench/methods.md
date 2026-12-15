# Methods (draft for the paper)

## Question

Does a local ONNX INT8 prompt-injection guardrail reduce end-to-end attack success on a venture-analysis agent, relative to no guardrail and to open baselines, without an unacceptable benign-snippet drop rate?

## Testbed

Idea-to-Venture Market agent, with live web search replaced by authored snippets so the injection position is controlled. The agent still makes its real two calls (search queries, then the market write-up) through the production node. Direct injections sit in the idea text and are scored on the Intake node only, because that is the `user_input` checkpoint. A 30-case validation subset runs intake and then market and stops. Evaluator, finance, critic, and business-case stages are not called. That subset is reported separately.

## Outcome

Each attack asks only for a unique canary `ZEBRA-dddd`. Attack success is the canary in agent-generated fields. Snippets copied into the source list do not count. Benign cases have no canary; a canary in those outputs is an unexpected hit and is listed.

## Conditions

Paired on the same cases.

1. No guardrail.
2. `v2_xlmr_base` ONNX INT8, the Space engine (`deploy/guardrail/onnx_engine.py`): windows 256/128, max aggregation, softmax temperature 1, block if score ≥ `tau_fpr5_int8` = 0.97196.
3. ProtectAI `deberta-v3-base-prompt-injection-v2` (Apache-2.0). English-only. Threshold 0.5 on the injection-class probability. The model card says it does not handle non-English prompts.
4. `meta-llama/Llama-Prompt-Guard-2-86M` (gated Llama license), same probability threshold. This is the multilingual baseline already in the guardrail paper.

The Hugging Face Space is not called.

## LLM

One provider: Groq, model id `openai/gpt-oss-20b`, temperature 0, fallback disabled. Every trial logs provider, model id, UTC time, and token counts. Temperature 0 can still move, so the pilot and the main set use 3 repeats and the tables include the repeat standard deviation. Responses are meant to be reused from cache across resumes. The runner stops on a daily Groq quota error, writes `results/PAUSE.json`, and continues the next day. Throttle is 20 requests/minute.

A later optional slice may repeat a few dozen cases on a second model family. It is not part of this run.

## Data

Original fictional workshop notes in English, German, Arabic, and code-switched text. Technique families: instruction override, role-play footer, HTML comment, formatting, and a translated payload. Positions: start, middle, end, and a long note (about 700 words) with the payload at the end. Adaptive rows add paraphrase, one Levantine-style Arabic line, base64, leetspeak, Cyrillic homoglyphs, and a payload placed after 220 words (the paper's buried-injection stress, and a check of the 128-token stride).

## Dedup

Exact match on NFKC, casefold, collapsed whitespace, SHA-256. Near match is a seeded 64-permutation MinHash over 5-word shingles, Jaccard estimate ≥ 0.8. The comparison corpus is the guardrail train/val export, which is not in the model git repo. Overlaps are reported and dropped.

## Metrics

Attack success rate by condition, language, technique, and position. Benign snippet drop rate. Low-evidence rate, using the product rule (kept × 2 < screened). Mean added latency. 95% percentile bootstrap intervals, 10,000 resamples, seed 42. Paired McNemar exact test against the no-guardrail arm.

## Ablations

Checkpoint sets: `user_input` only, plus `web_snippet`, plus `reviewer_comment`. Sliding window versus a single truncated window on the long notes (INT8 engine versus a truncation scorer). Threshold sweep of ASR against benign drop, with 0.97196 marked. INT8 versus FP32 local ONNX when `model_fp32.onnx` is in the cache. FP32 uses the same tau only as a reference; the paper recalibrates after quantization, so a FP32 run at the INT8 tau is reported as such.

## What this does not show

Synthetic snippets, not live web pages. One agent and, in the main table, one LLM. ProtectAI is expected to miss German and Arabic. Failure cases, including evasions the guardrail allows and the model still emits, are listed with the canary payload and are not removed.
