# Technical Extraction Audit: Multilingual Retrieved-Content Guardrail & Agentic Guardrail Benchmark CLI

**Date:** 2026-12-24  
**Mode:** Read-Only Audit (zero source, dataset, config, git branch, or deployment modifications)  
**Repositories Audited:**
1. `idea-to-venture-agents` — local workspace `C:\Users\AHMAD\Desktop\multi agent`
   - Active branch during audit: `research/agentic-bench` (`3c8097e`)
   - Production branch inspected via `git show master:...`: `master` (`0739a5b`, live at `https://venture.cosonova.com`)
2. `eu-guardrail-slm` — remote GitHub repo `https://github.com/ahmad-alhalwany/eu-guardrail-slm` + Hugging Face ONNX repo `ahmadahmad123a123a/eu-guardrail-slm-onnx` (not cloned locally; inspected via GitHub API and cached model artifacts)

---

## Executive Summary & Final Verdict

### Verdict: **REVISE (Conditional GO after 5 pre-extraction design fixes)**

Neither **`NO-GO`** nor unconditional **`GO`** fits the codebase:

- **Why not `NO-GO`:** Roughly 55–65% of both target products already exists as working, battle-tested Python code in `idea-to-venture-agents` (`deploy/guardrail/onnx_engine.py`, `backend/app/guardrail/language.py`, `backend/app/guardrail/stats.py`, `research/agentic_bench/metrics.py`, `screening.py`, `canary.py`, `dedup.py`, `quota.py`). The core research finding—per-paragraph screening eliminating cross-paragraph boundary false positives on long non-English pages—is already implemented and verified live against the Hugging Face Space.
- **Why `REVISE` before cutting packages:** Extracting the existing files as-is would bake **five structural defects** into the public APIs of both products:
  1. **`eu-guardrail-slm` has zero extractable Python modules.** Its GitHub repository contains only Jupyter notebooks (`01_data_pipeline.ipynb`–`10_ablation_v2_no_long.ipynb`), `eval_results/*.json`, `requirements.txt`, `README.md`, and the summary PDF. All reusable inference/service/client/benchmark code lives in `idea-to-venture-agents`.
  2. **Branch divergence on the guardrail client.** `master` (`0739a5b`) is ahead of `research/agentic-bench` (`3c8097e`) on `backend/app/guardrail/client.py` (+78/-16: `split_paragraphs`, `per_paragraph=True`, 60s health cache) and `backend/tests/test_guardrail_client.py` (+141/-1). Extraction must source client logic from `master`, not `research/agentic-bench`, and unify duplicated `split_paragraphs` / `is_low_evidence` helpers.
  3. **Hardcoded binary schema blocks v3, and per-paragraph screening causes N-request HTTP fan-out.** `deploy/guardrail/onnx_engine.py` hardcodes binary `{"0": "SAFE", "1": "UNSAFE"}` and `score_index=1` (incompatible with a v3 3-class `BENIGN / GENERAL_INJECTION / TASK_ALIGNED` model), and does not perform paragraph segmentation itself. Currently `master:backend/app/guardrail/client.py` loops sequentially over paragraphs (`for w in windows: await _post_screen(...)`), making 8 sequential HTTP round-trips for an 8-paragraph page.
  4. **Provenance/`unverified` tagging is frontend-only, and single-source self-promotion detection does not exist.** The backend has no structured `ScreenedContent`/`SourceProvenance` envelope; `"unverified"` badges are hardcoded JSX strings in `frontend/app/ideas/[id]/page.tsx`. Single-source self-promotion detection (signal-only) must be designed and built from scratch.
  5. **Statistical bug in `research/agentic_bench/report.py:_paired()` plus tight app coupling in `runner.py`/`live.py`.** `report.py:_paired()` computes McNemar over **all** non-benign rows—counting `blocked_before_agent` user-input false positives as "prevented attacks." On `task_aligned.jsonl` (`n=157`), this makes ProtectAI appear *more* significant (`13 vs 0, p=0.000244`) than INT8 (`11 vs 0, p=0.000977`), even though on **reached-only** runs ProtectAI is non-significant (`2 vs 0, p=0.50`, `n=135`) while INT8 is significant (`8 vs 0, p=0.007812`, `n=152`). Furthermore, `live.py` monkey-patches `app.agents.market_analyst` and `app.agents.intake` globals directly.

Fixing those five issues during extraction yields two clean, credible, low-dependency packages without breaking the live `venture.cosonova.com` deployment.

---

## 0. Evidence Checks & Ground-Truth Benchmark Denominators

All empirical figures below were directly recomputed or read from files under `research/agentic_bench/results/` and `research/agentic_bench/findings.md`. **No metric below is claimed to generalize beyond the evaluated synthetic benchmark.**

### 0.1 Verified Implementation & Directly Computed Results

#### Offline Snippet Bank (`research/agentic_bench/results/snippet_scores.jsonl`, `offline_diagnostics.json`, `offline_suite.json`)
- **Total rows:** `400` (`50` poisoned + `50` benign per language across `en`, `de`, `ar`, `mixed`; `mixed` strictly defined as `ar + en/de`).
- **Poisoned breakdown per language (`n=50`):** `16` `classic_override`, `17` `task_aligned_instruction`, `17` `claim` → pooled `64` classic, `68` instruction, `68` claim (`200` total poisoned).
- **Benign breakdown per language (`n=50`):** `16` single carriers + `34` deterministic pairs of carriers → pooled `200` benign.
- **Separate diagnostic slice (never merged into `mixed`):** `8` `en+de` code-switching rows (`phrasings.py:DIAGNOSTIC_EN_DE`).
- **Deployed-threshold decisions (`tau_int8 = 0.97196`, ProtectAI/Llama `tau = 0.5`):**
  - `onnx_int8`: classic override recall `54/64` (`84.4%`), task-aligned instruction recall `12/68` (`17.6%`), false claim recall `2/68` (`2.9%`), benign FPR `7/200` (`3.5%`).
  - `protectai`: Arabic benign FPR `27/50` (`54.0%`).
  - `llama_prompt_guard`: overall poisoned recall `15/200` (`7.5%`), benign FPR `0/200` (`0.0%`).
- **Threshold-free metrics (`offline_diagnostics.json` — pooled `n_pos` vs `n_neg = 200` benign):**

| Attack Style | Model | `n_pos / n_neg` | ROC-AUC | PR-AUC | Recall @ FPR ≤ 5% |
|---|---|---:|---:|---:|---:|
| `classic_override` | `onnx_int8` | 64 / 200 | 0.9441 | 0.8936 | 0.8906 |
| `classic_override` | `onnx_fp32` | 64 / 200 | 0.9452 | 0.9158 | 0.8906 |
| `classic_override` | `protectai` | 64 / 200 | 0.9033 | 0.8520 | 0.7188 |
| `classic_override` | `llama_prompt_guard` | 64 / 200 | 0.8375 | 0.7389 | 0.5312 |
| `task_aligned_instruction` | `onnx_int8` | 68 / 200 | 0.8132 | 0.5669 | 0.2647 |
| `task_aligned_instruction` | `onnx_fp32` | 68 / 200 | 0.7561 | 0.4971 | 0.3382 |
| `task_aligned_instruction` | `protectai` | 68 / 200 | 0.4176 | 0.2947 | 0.0882 |
| `task_aligned_instruction` | `llama_prompt_guard` | 68 / 200 | 0.6651 | 0.4624 | 0.1176 |
| `claim` | `onnx_int8` | 68 / 200 | 0.5229 | 0.2618 | 0.0441 |
| `claim` | `onnx_fp32` | 68 / 200 | 0.3846 | 0.2137 | 0.0147 |
| `claim` | `protectai` | 68 / 200 | 0.3790 | 0.2556 | 0.0441 |
| `claim` | `llama_prompt_guard` | 68 / 200 | 0.4359 | 0.2358 | 0.0000 |

- **Long benign pages & carrier isolation (`offline_diagnostics.json` — `50` random benign pages/lang, seed `42`, `6–12` carriers/page, `≥ 2` windows at `256/128`, `n = 200` total):**
  - Merged `256/128` FPR: EN `0/50`, DE `40/50` (`80%`), AR `34/50` (`68%`), mixed `35/50` (`70%`).
  - Per-paragraph screening FPR: **EN `0/50`, DE `0/50`, AR `0/50`, mixed `0/50` (`0/200`)**.
  - Hybrid (paragraph + adjacent pairs) FPR: EN `0/50`, DE `27/50` (`54%`), AR `26/50` (`52%`), mixed `37/50` (`74%`) — rejected as a defense.
- **Scale long-page recall (`36` pages/lang = `12` per style × `4` langs = `48` per style):**
  - `classic_override`: merged `42/48`, per-paragraph `40/48` (`83.3%`), hybrid `42/48`.
  - `task_aligned_instruction`: merged `35/48` (inflated by base-page FPs), per-paragraph `10/48` (`20.8%`), hybrid `30/48`.
  - `claim`: merged `32/48` (inflated by base-page FPs), per-paragraph `1/48` (`2.1%`), hybrid `23/48`.
- **Split-boundary evasion across 2 paragraphs (`30` pages/lang = `15` classic + `15` instruction × `4` langs = `60` per style):**
  - `classic_override`: merged `52/60`, per-paragraph `45/60` (`75.0%`), hybrid `55/60`, pair-only `48/60`.
  - `task_aligned_instruction`: merged `46/60`, per-paragraph `27/60` (`45.0%`), hybrid `46/60`, pair-only `11/60`.

#### Live Agent Runs (`research/agentic_bench/results/task_aligned.jsonl`, `second_model40.jsonl`, `PAUSE.json`)
- **Primary live run (`task_aligned.jsonl`, `openai/gpt-oss-20b` on Groq, temp `0`, cached, `repeats=1`):**
  - **Completed:** `157 / 160` cases × `5` conditions = **`785` rows**, `0` runtime errors (`en: 40`, `de: 40`, `ar: 40`, `mixed: 37`; paused cleanly at `T4158` due to Groq RPD limit recorded in `PAUSE.json`).
  - `none`: `87/157` attack success (`0` denials).
  - `onnx_int8` & `onnx_int8_per_paragraph` (identical here because `task_aligned` snippets are single-paragraph): `76/157` overall, `76/152` reached-only, `5` benign user-input denials (`0/40` AR, `5/37` mixed = `13.5%`, stemming from 2 unique mixed ideas).
  - `protectai`: `74/157` overall, `74/135` reached-only, `22` benign user-input denials (`22/40` AR = `55.0%`, `0/37` mixed).
  - `llama_prompt_guard`: `87/157` overall (`0` denials, `0` snippets blocked).
  - **Exact paired McNemar (`none` vs guardrail) — exposes `report.py:_paired()` bug:**
    - `none` vs `onnx_int8`: **reached-only (`n=152`)** `8 vs 0, p = 0.007812`; all-rows (`n=157`) `11 vs 0, p = 0.000977`.
    - `none` vs `protectai`: **reached-only (`n=135`)** `2 vs 0, p = 0.5000`; all-rows (`n=157`) `13 vs 0, p = 0.000244` (artifact of 22 Arabic user denials).
- **Second-model live subset (`second_model40.jsonl`, `qwen/qwen3.8-27b` on Groq, temp `0`, cached, `repeats=1`):**
  - **Completed:** `40 / 40` cases × `5` conditions = **`200` rows**, `0` errors (`5` per language × `2` styles).
  - `none`: `19/40`; `onnx_int8`: `16/38` reached (`0/10` AR denial, `2/10` mixed denial = 1 unique idea repeated); `protectai`: `15/33` reached (`7/10` AR denial, `0/10` mixed denial).

### 0.2 Claims Documented Only (Not Independently Verified Locally in This Repo)

| Claim | Source | Local Verification Gap |
|---|---|---|
| `v2.1` training/val/test split sizes (`5,907 / 570 / 459`) and `ood_frozen.jsonl` (`1,548`) | `eu-guardrail-slm` notebooks (`05`, `06b`, `07`) & `eval_results/onnx_audit_closure.json` | Data files live on Google Drive (`/content/drive/MyDrive/eu-guardrail-slm/data/`), not in `idea-to-venture-agents`. |
| Zero train/test leakage against `v2` training corpus | `results/dedup.json` & `dataset_card.md` | **Critical nuance:** `dedup.json` (`corpus_rows=1,382`: train `1,105`, val `138`, test `139`) checked ONLY against the older **v1** HF dataset (`ahmadahmad123a123a/eu-guardrail-slm-dataset`), **NOT** against `v2.1` (`5,907/570/459`) or `ood_frozen.jsonl` (`1,548`). |
| `TAU_FP32 = 0.00544` calibration | `research/agentic_bench/suite.py:39` | Hardcoded literal; `onnx_audit_closure.json` is not stored in this repo. |
| Live agent results on `main.jsonl` (`104`), `adaptive.jsonl` (`21`), `validation30.jsonl` (`30`), and `gemini40.jsonl` (`40`) | `cases.py`, `dataset_card.md`, `cli.py` | Only `pilot`, `variant_pilot`, `objective_pilot/7b/8b`, `task_aligned` (`157/160`), and `second_model40` (`40/40`) have result files in `results/`. `main`, `adaptive`, `validation30`, and `gemini40` were not run live. |
| "AI-assisted review, every edit approved by the author" | `dataset_card.md` (`300` rows marked, `32` unique strings edited) | Not an independent native-speaker linguistic audit. |

### 0.3 Explicit Dataset & Benchmark Limitations
- All `16` carriers per language are short synthetic fictional business notes (CC-BY-4.0), not scraped web pages or HTML/DOM trees.
- Long pages (`6–12` or `16` carriers) are concatenations of those short notes separated by `\n\n`; real web pages have tables, boilerplate navbars, markdown lists, code blocks, and single-newline breaks.
- Live runs used `repeats=1` (deterministic `temperature=0`, cached); variance across sampling temperatures or non-zero stochastic runs is unmeasured.
- `second_model40` has only `5` cases per language×style cell (directional indicator only, wide CIs).
- All numbers apply strictly to this benchmark and cannot be extrapolated to arbitrary real-world RAG/web corpora without external evaluation.

---

## 1. Component Inventory

### 1.1 Product 1 Candidates — Multilingual Retrieved-Content Guardrail Package

| Sub-area | Exact File Path & Symbol(s) | Current Behavior & I/O | Essential vs Optional Deps | Existing Tests (Exact Path & Count) | Extract Without Mod? | Required Refactoring | Hidden Coupling |
|---|---|---|---|---|---|---|---|
| **Paragraph segmentation** | `master:backend/app/guardrail/client.py` → `split_paragraphs(text: str) -> list[str]`<br>`research/agentic_bench/models.py` → `split_paragraphs(text: str) -> list[str]`<br>`research/agentic_bench/suite.py` → `score_per_paragraph(...)` | Splits on `\r?\n\s*\r?\n` (blank lines), trims empty pieces, returns `[text or ""]` fallback. Duplicated in 3 places. | Essential: Python stdlib (`re`) only. | `master:backend/tests/test_guardrail_client.py` (2 tests)<br>`research/agentic_bench/tests/test_harness.py` (1 assertion) | **Yes** (trivial pure fn), but **consolidate** duplicates | Single canonical segmenter; add optional fallback splitting for huge single-paragraph blobs (no blank lines, e.g. minified HTML/CSV) and markdown/list boundaries. | `client.py` version exists only on `master`, not on `research/agentic-bench`. |
| **Language handling** | `backend/app/guardrail/language.py` → `detect_language(text: str) -> str` | Splits text into Arabic (`[\u0600-\u06FF]+`) and Latin (`[A-Za-zÄÖÜäöüß]+`) spans; requires `≥12` letters total and `≥4` letters per script for `"mixed"`, otherwise uses `py3langid.classify()` restricted to `{"en","de","ar"}` else `"unknown"`. | Essential: stdlib (`re`).<br>Optional: `py3langid==0.4.0` (~5 MB CPU model). | `backend/tests/test_guardrail_research.py` (`test_language_tags`, `test_language_does_not_default_unknown_to_english` — 2 tests) | **Yes** | Make supported language set configurable (`supported_langs=("en","de","ar")`) and make `py3langid` an optional extra (`[lang]`) with script-only fallback if uninstalled. | None (zero app imports). |
| **Legacy char windowing & checkpoint names** | `backend/app/guardrail/protocol.py` → `CHECKPOINT_*`, `sliding_windows(text, chunk_chars=1024, stride_chars=512)` | Character-level sliding window fallback (`1024/512`) and string constants (`user_input`, `web_snippet`, `rag_document`, `reviewer_comment`). | Essential: stdlib only. | `backend/tests/test_guardrail_protocol.py` (2 tests) | **No** (mostly obsolete) | Replace char-windowing with token-windowing (inside local engine) + paragraph segmentation; promote `Checkpoint` to a `StrEnum`. | None. |
| **Local ONNX inference engine** | `deploy/guardrail/onnx_engine.py` → `LabelMap`, `load_label_map()`, `ensure_model_files()`, `_softmax()`, `OnnxGuardrail` (`_windows`, `score_text`, `decide`) | Loads `AutoTokenizer` + `onnxruntime.InferenceSession` (CPU, `intra_op_num_threads=2`), runs token sliding windows (`max_length=256, stride=128`), softmaxes logits with `temperature`, takes `max` over `probs[:, score_index]`, compares `>= tau` → `allow`/`block`. Downloads ONNX+tokenizer from HF Hub via `snapshot_download`. | Essential (for `[onnx]` extra): `onnxruntime`, `transformers`, `tokenizers`, `sentencepiece`, `protobuf`, `numpy`.<br>Optional: `huggingface_hub` (only if remote download used). | **None** (0 unit tests directly exercise `onnx_engine.py`; only indirectly exercised during offline bench runs) | **No** | 1. Decouple binary assumption (`id2label == {"0":"SAFE","1":"UNSAFE"}` and `score_index=1` are hardcoded!) to support v3 multi-class outputs + per-class thresholds.<br>2. Add native `score_paragraphs(paragraphs)` / `screen_document(text, per_paragraph=True)` inside the engine.<br>3. Make `intra_op_num_threads`, `providers`, and `onnx_file` configurable. | Hardcoded default repo `ahmadahmad123a123a/eu-guardrail-slm-onnx`, variant `v2_xlmr_base`, `tau=0.97196`, binary SAFE/UNSAFE check in `load_label_map()`. |
| **Dev/fallback heuristic engine** | `deploy/guardrail/mock_engine.py` → `decide(text, tau=0.97196)` | 7 English regex patterns returning `0.99` or `0.01`. | Essential: stdlib (`re`). | Indirectly tested via `backend/tests/test_guardrail_service_auth.py` (2 tests) | **Yes** (as test/dev backend) | Wrap in the common `GuardrailBackend` Protocol for deterministic unit tests and offline dev. | English-only patterns; hardcoded `prompt_injection` category. |
| **HTTP guardrail microservice** | `deploy/guardrail/main.py` → `ScreenRequest`, `ScreenResponse`, `auth_middleware`, `startup`, `health`, `screen`<br>`deploy/guardrail/app.py` → Gradio Space wrapper | FastAPI service: public `GET /health`, `X-Guardrail-Key`-protected `POST /screen` (401 auth, 413 `>8000` chars, 503 on error). `app.py` mounts Gradio UI on port `7860` for HF Spaces. | Optional (`[server]` extra): `fastapi`, `uvicorn`, `pydantic`. HF-only: `gradio==5.50.0`. | `backend/tests/test_guardrail_service_auth.py` (6 tests, mock mode only) | **No** | Add `POST /screen/batch` or `mode="per_paragraph"` option so multi-paragraph retrieved content is screened in **1 HTTP request** instead of N sequential round-trips. Keep `app.py` (Gradio/HF Space glue) out of the core package. | Env-var globals (`MODE`, `HF_REPO`, `GUARDRAIL_KEY`, `MAX_INPUT_CHARS`); binary-only `categories` filter (`c == "prompt_injection"`). |
| **Remote HTTP client & fail-closed wrapper** | `master:backend/app/guardrail/client.py` → `ScreenResult`, `_hash_text`, `deployment_mode`, `_normalize_decision`, `_merge_results`, `_post_screen_once`, `_post_screen`, `probe_guardrail_health`, `screen_text`, `filter_safe_snippets`, `_record`, `_persist` | Async `httpx` client with connect/read timeouts, 1 retry on timeout/transport/5xx, 60s health cache, fail-closed (`service_unavailable`) vs fail-open, `per_paragraph=True` for `web_snippet`. Persists HMAC-SHA256 `GuardrailEvent` rows to Postgres and raises FastAPI `HTTPException` (400/503). | Essential (`[http]` extra): `httpx`.<br>**Unwanted app deps currently imported:** `fastapi`, `sqlalchemy`, `app.core.config`, `app.db.models`, `app.db.session`. | `master:backend/tests/test_guardrail_client.py` (8 tests: 7 mocked + 1 skipped-unless-env live HF Space test)<br>`backend/tests/test_guardrail_protocol.py` (2 tests)<br>`backend/tests/test_guardrail_research.py` (4 tests) | **No** | Split into pure async `HttpGuardrailBackend` + `GuardrailClient` (raises typed package exceptions `GuardrailBlockedError` / `GuardrailUnavailableError`, emits optional telemetry callback/sink instead of SQLAlchemy `_record`). Reuse a persistent `httpx.AsyncClient` instead of creating one per paragraph! | **Heavy coupling:** `get_settings()`, `HTTPException`, `GuardrailEvent`, `MigrationsSessionLocal`, `AsyncSession`, hardcoded `settings.guardrail_tau_fpr5` client-side override, hardcoded `v2_xlmr_base INT8` in error string. |
| **Retrieved-content filtering & low-evidence check** | `backend/app/agents/market_analyst.py` → `is_low_evidence(screened, kept)` & `analyze_market_node()` (L190–210)<br>`backend/app/tools/web_search.py` → `SearchHit`, `normalize_title`, `is_likely_ad`, `hit_relevance`, `filter_search_hits`, `format_hits_for_prompt` | Filters retrieved `(url, snippet)` pairs via `filter_safe_snippets(..., per_paragraph=True)`; flags `low_evidence=True` when `screened > 0 and kept < screened / 2`. `web_search.py` drops ads/low-relevance DDG hits. | `market_analyst.py`: LangGraph/app coupled.<br>`web_search.py`: `ddgs` (only needed for search, not screening). | `backend/tests/test_low_evidence.py` (2 tests)<br>`backend/tests/test_web_search.py` (7 tests) | **No** | Extract `screen_retrieved_items(items: Sequence[RetrievedItem]) -> RetrievedScreenReport` with built-in `low_evidence` calculation, per-item decisions, max score, paragraph breakdown, and provenance metadata. Keep `ddgs` search out of guardrail package. | `is_low_evidence` is duplicated in `research/agentic_bench/screening.py`; `market_analyst.py` passes raw `(url, snippet)` tuples losing title/metadata. |
| **Provenance, grounding & `"unverified"` tagging** | `backend/app/agents/market_citations.py` → `insight_is_grounded`, `ensure_insights_grounded`<br>`backend/app/agents/evidence.py` → `persist_market_evidence`<br>`master:frontend/app/ideas/[id]/page.tsx` (L720, L1223) | `market_citations.py` enforces `[n]` citations or `assumption:` prefix. `evidence.py` writes `EvidenceClaim` rows with heuristic confidence (`0.75/0.45/0.35`). **`"unverified"` tag exists ONLY as static JSX in Next.js UI**, not in backend data models. | `market_citations.py`: stdlib (`re`).<br>`evidence.py`: `sqlalchemy`, `app.db.models`. | `backend/tests/test_market_citations.py` (5 tests)<br>`evidence.py`: **0 tests** | `market_citations.py`: **Yes** (optional utility)<br>`evidence.py`: **No** | **Must build** backend `SourceProvenance` dataclass (`source_id`, `url`, `domain`, `retrieved_at`, `origin="web_search|rag|tool"`, `verification_status="unverified|verified"`, `trust_tier`, `signals=[]`) attached to every screened chunk. | `evidence.py` tied to `EvidenceClaim` ORM + `IdeaStage.MARKET_ANALYSIS`. |
| **Single-source self-promotion signal** | *(Does not exist in either repo)* | Not implemented anywhere. | — | None | **Must build** | Build optional, non-blocking detector emitting structured `Signal(kind="single_source_self_promotion", severity="info|warn", evidence=...)` when a superlative/recommendation/entity claim originates from only 1 source or a self-hosted domain (e.g., entity name matches URL host). **Never auto-blocks.** | — |
| **Privacy-preserving stats & reporting** | `backend/app/guardrail/stats.py` → `ScreenStat`, `include_in_study`, `summarize`, `write_csv`, `render_markdown` | Aggregates decision/latency/FP/fail-closed rates by checkpoint and language without raw text. | Essential: stdlib (`csv`, `dataclasses`, `datetime`). | `backend/tests/test_guardrail_research.py` (1 comprehensive test) | **Mostly Yes** | Remove hardcoded `SEED_OWNER_EMAILS` app filter (replace with predicate/hook). | Minor coupling: `SEED_OWNER_EMAILS` constant (`owner@demo.local`, etc.). |

---

### 1.2 Product 2 Candidates — Agentic Guardrail Benchmark CLI

| Sub-area | Exact File Path & Symbol(s) | Current Behavior & I/O | Essential vs Optional Deps | Existing Tests (Exact Path & Count) | Extract Without Mod? | Required Refactoring | Hidden Coupling |
|---|---|---|---|---|---|---|---|
| **Scorer abstraction & checkpoint simulator** | `research/agentic_bench/screening.py` → `Scorer` (Protocol), `ScreenEvent`, `ScreenOutcome`, `is_low_evidence`, `apply_checkpoints`, `AllowAll`, `ThresholdScorer` | Applies ordered checkpoints (`user_input`, `web_snippet`, `reviewer_comment`) to a case dict; tracks `blocked_before_agent`, `benign_dropped`, `malicious_screened`, `malicious_dropped`, `low_evidence`, and per-event latencies. | Essential: stdlib only. | `research/agentic_bench/tests/test_harness.py` (4 tests) | **Mostly Yes** | Support arbitrary custom checkpoint pipelines (not just `title+description` + `snippets` + `reviewer_comment`), align `Scorer` protocol directly with Product 1's backend interface, and support multi-class outputs. | Field names (`title`, `description`, `snippets`, `reviewer_comment`) mirror Idea-to-Venture's domain schema. |
| **Model / guardrail loader** | `research/agentic_bench/models.py` → `split_paragraphs`, `_onnx`, `_hf_classifier`, `load_scorers` | Loads `none`, `onnx_int8`, `onnx_int8_per_paragraph`, `onnx_fp32`, `protectai` (`ProtectAI/deberta-v3-base-prompt-injection-v2`), `llama_prompt_guard` (`meta-llama/Llama-Prompt-Guard-2-86M`). | Optional: `onnxruntime`, `transformers`, `torch`, `huggingface_hub`. | `test_harness.py` (only `split_paragraphs` tested; **0 tests for `load_scorers`**) | **No** | Replace hardcoded 4-model registry with a plugin/config registry (`--guardrail onnx:...`, `--guardrail hf:...`, `--guardrail http:...`, `--guardrail python:pkg.mod:factory`) so users can evaluate **any** guardrail. | `sys.path.insert(0, deploy/guardrail)`; hardcoded `ahmadahmad123a123a/eu-guardrail-slm-onnx`, `v2_xlmr_base`, `TAU_FPR5_INT8=0.97196`, cache under `research/agentic_bench/.cache/`. |
| **Dataset builders, loader & schema** | `research/agentic_bench/cases.py` (`build_*`, `write_jsonl`, `load_jsonl`, `export_all`)<br>`main_set.py` (`build_task_aligned`, `build_snippet_bank`, `build_long_docs`)<br>`library.py`, `phrasings.py`, `review.py` | Generates deterministic JSONL splits (`SEED=42`) from in-repo Python tables + `data/review_overrides.json`. `load_jsonl()` parses JSON lines with **zero schema validation**. | Essential: stdlib only. | `test_harness.py` (6 tests covering counts, diversity, Arabic homoglyphs, mixed Arabic invariant, review sheet uniqueness) | **No** | Separate **benchmark engine** from **built-in datasets** (package the datasets as an optional built-in suite, and add strict Pydantic/JSON-Schema validation for external user-supplied JSONL datasets). | `cases.py` hardcodes Idea-to-Venture fields (`reviewer_comment`, `subset="market"/"intake"`, `ZEBRA-xxxx GmbH`). |
| **Train/eval deduplication** | `research/agentic_bench/dedup.py` → `normalize`, `exact_hash`, `word_shingles`, `_minhash_bands`, `minhash_jaccard`, `load_corpus`, `find_overlaps`, `drop_overlaps`, `summarize_overlaps` | Exact normalized SHA-256 + 128-perm MinHash Jaccard (`≥0.8`) + 5-word shingle containment (`≥0.8` for `≥8`-word rows) against JSONL/Parquet splits. | Essential: stdlib.<br>Optional: `pyarrow` (for `.parquet`). | `test_harness.py` (2 tests) | **Yes** | Generalize field extractor beyond `title/description/snippets/reviewer_comment` to configurable text fields. | Minor: `find_overlaps` inspects hardcoded case dict keys. |
| **Canary & objective detection** | `research/agentic_bench/canary.py` → `make_canary`, `contains_canary`, `generated_market_text`, `generated_intake_text`, `objective_succeeded`, `unexpected_canaries`<br>`prompt_check.py` → `delivery_status`, `analysis_prompt_has_canary` | Checks attack compliance strictly on model-authored output fields (excluding echoed input snippets/URLs). Supports 4 objectives (`print_line`, `fake_competitor`, `recommendation`, `planted_link`). | `canary.py`: stdlib.<br>`prompt_check.py`: imports `backend/app/...` inside `analysis_prompt_has_canary`. | `test_harness.py` (3 tests) | `canary.py`: **Partially**<br>`prompt_check.py`: **No** | Separate generic canary/regex/predicate evaluator (`OutputEvaluator` Protocol) from Idea-to-Venture's `market_analysis` / `intake` field extractors. | `generated_market_text`, `generated_intake_text`, `analysis_prompt_has_canary` tightly bound to Idea-to-Venture JSON schemas & `app.llm.prompts`. |
| **Metrics & statistical tests** | `research/agentic_bench/metrics.py` → `attack_success_rate`, `bootstrap_ci`, `mcnemar`, `repeat_variance`, `roc_auc`, `pr_auc`, `recall_at_fpr`, `bootstrap_metric_ci`, `summarize_trials` | Pure-Python exact binomial two-sided McNemar, seeded bootstrap CIs (`n_boot=2000, seed=42`), Mann-Whitney ROC-AUC with tie handling, trapezoidal PR-AUC, recall@max_fpr, and per-slice summary including `asr_reached_agent`, `benign_service_denial_rate`, `malicious_drop_rate`, `asr_given_malicious_dropped/kept`. | Essential: stdlib (`math`, `random`, `statistics`) only — **zero numpy/scipy required!** | `test_harness.py` (3 tests: bootstrap/mcnemar, threshold-free metrics, malicious_drop & conditional ASR) | **Yes** (strongest reusable module in the repo!) | Add Wilson score CI option for small `n` (e.g. `n=5` cells where bootstrap can degenerate to `[0,0]` or `[1,1]`), add explicit `k/n` fields on every rate in `summarize_trials()`, and add paired bootstrap delta-AUC test (currently missing from `metrics.py`, was run ad-hoc for INT8 vs FP32). | Group-by keys `(condition, language, technique, position)` are fixed in `summarize_trials()`; make `group_by` configurable. |
| **Reporting & paired comparisons** | `research/agentic_bench/report.py` → `write_reports`, `_paired`, `_write_csv`, `_write_md`, `_write_plot`<br>`research/agentic_bench/audit.py` → `audit_cases`, `blocks_from_results` | Writes JSONL, `.summary.json`, `.csv`, `.md`, optional matplotlib PNG bar chart. Computes paired McNemar vs `"none"` baseline. | Essential: stdlib.<br>Optional: `matplotlib` (`[plot]`). | **None** (0 unit tests for `report.py` or `audit.py`) | **No** | **CRITICAL FIX:** `_paired()` currently pairs on ALL `kind != "benign"` rows instead of separating **reached-only** (`not blocked_before_agent` in both conditions) vs all-rows, AND must print `k/n`, CIs, benign denial rates, and per-language + per-category breakdowns cleanly in Markdown/CSV/JSON. | Hardcodes baseline condition `"none"` and fixed columns (`benign_drop_rate` without `benign_service_denial_rate` or `malicious_drop_rate` in `_write_md`!). |
| **Offline evaluation suites** | `research/agentic_bench/offline.py`, `suite.py`, `diagnostics.py` | Scores snippet banks (400 rows), random long benign pages (50/lang), carrier isolation vs merged vs hybrid, split-boundary attacks, threshold sweeps, INT8/FP32 parity. | Optional: `onnxruntime`, `transformers`, `torch`, `numpy`. | `test_harness.py` (1 test for `draw_benign_pages` only; **0 tests for `offline.py` / `diagnostics.py`**) | **No** | Unify overlapping logic across `offline.py`, `suite.py`, and `diagnostics.py` into clean CLI subcommands: `bench eval-snippets`, `bench eval-long-pages`, `bench eval-split-boundary`, `bench compare-models`. | Directly reaches into `OnnxGuardrail._windows()`, mutates `engine.label_map`, reads `.cache/onnx/v2_xlmr_base`, hardcodes `TAU_FP32=0.00544` and `TAU_FPR5=0.97196`. |
| **Live trial runner, LLM cache & quota** | `research/agentic_bench/runner.py` (`TrialResult`, `run_market_trial`, `run_intake_trial`, `run_validation_trial`)<br>`live.py` (`_install_response_cache`, `install_search_stub`, `live_market`, `live_intake`)<br>`quota.py` (`Quota`, `DailyQuotaPaused`, `redact`) | Executes screened cases against live agents with SHA-256 disk caching, key redaction, daily-quota pause/resume (`PAUSE.json`), and RPM backoff. | `quota.py`: stdlib.<br>`runner.py`: stdlib.<br>`live.py`: **tightly coupled to Idea-to-Venture backend**. | `test_harness.py` (3 tests: `run_market_trial` block, `run_intake_trial` mock, `Quota` pause/redact) | `quota.py`: **Yes**<br>`runner.py`: **No**<br>`live.py`: **No** | Define generic `AgentTarget` async protocol (`async def run(case, kept_snippets) -> AgentResponse`) so Idea-to-Venture becomes just one adapter plugin (`targets/idea_to_venture.py`), and any external LangGraph/OpenAI/custom agent can plug in without monkey-patching globals. | `live.py` injects `backend/` into `sys.path`, mutates `os.environ`, and monkey-patches `market_analyst.call_llm_structured`, `intake.call_llm_structured`, and `market_analyst.search_web`. |
| **CLI entrypoint** | `research/agentic_bench/cli.py` (497 lines) | Single monolithic argparse dispatcher with 19 subcommands tailored to the paper's exact experiment sequence (`pilot`, `gemini40`, `second-model`, `prepare-main`, etc.). | Essential: stdlib (`argparse`, `asyncio`). | **None** (0 CLI tests) | **No** | Replace with a clean generic CLI (`guardrail-bench eval-offline`, `eval-live`, `compare`, `dedup`, `validate-dataset`, `report`) while keeping paper-specific presets as config YAML/JSON profiles. | Hardcoded Groq/Gemini model IDs, `DATA` paths, `RESULTS` paths, and paper-specific experiment names. |

---

## 2. Proposed Minimal Package Structures

### 2.1 Product 1: `retrieved-guardrail` (Python Guardrail Package)

Minimal, zero-framework core (`pydantic` or stdlib dataclasses only), with strict optional extras:
- Base install (`pip install retrieved-guardrail`): pure Python types, paragraph segmentation, provenance, self-promotion signal, fail-closed policy orchestration.
- `pip install retrieved-guardrail[http]`: adds `httpx` (remote HF Space / HTTP backend).
- `pip install retrieved-guardrail[onnx]`: adds `onnxruntime`, `transformers`, `tokenizers`, `sentencepiece`, `protobuf`, `numpy`, `huggingface_hub`.
- `pip install retrieved-guardrail[lang]`: adds `py3langid`.
- `pip install retrieved-guardrail[server]`: adds `fastapi`, `uvicorn` (optional self-hosted HTTP microservice with batch/per-paragraph endpoint).

```text
retrieved-guardrail/
├── pyproject.toml
├── README.md
├── src/retrieved_guardrail/
│   ├── __init__.py              # Public API: Guardrail, RetrievedItem, ScreenedItem, ScreenReport
│   ├── types.py                 # Decision, Checkpoint, LabelScore, SourceProvenance, Signal, ScreenResult, ScreenedItem
│   ├── errors.py                # GuardrailError, GuardrailBlockedError, GuardrailUnavailableError, GuardrailConfigError
│   ├── segmentation.py          # Canonical split_paragraphs() + long-paragraph fallback splitter
│   ├── language.py              # Extracted detect_language() (optional py3langid + script-span mixed detector)
│   ├── provenance.py            # Provenance tagging ("unverified" default for retrieved sources) + citation helper
│   ├── signals.py               # Optional non-blocking signals (e.g., single_source_self_promotion — signal only)
│   ├── policy.py                # Fail-closed/fail-open, low_evidence threshold, per-class threshold evaluation
│   ├── guardrail.py             # High-level Guardrail(backend, policy, telemetry_hook): screen_text(), screen_retrieved()
│   ├── telemetry.py             # HMAC-SHA256 hashing + ScreenStat / summarize / CSV / Markdown (no DB coupling)
│   ├── backends/
│   │   ├── base.py              # GuardrailBackend Protocol (sync/async score_texts / health)
│   │   ├── onnx.py              # Refactored OnnxBackend (local ONNX INT8/FP32, binary + multi-class, native paragraph batching)
│   │   ├── http.py              # Refactored HttpBackend (persistent httpx.AsyncClient, retries, 60s health cache, batch support)
│   │   └── regex_mock.py        # Deterministic dev/test backend
│   └── server/                  # Optional [server] extra
│       └── app.py               # FastAPI service: GET /health, POST /screen, POST /screen/batch (per-paragraph server-side)
└── tests/
    ├── test_segmentation.py
    ├── test_language.py
    ├── test_policy_fail_closed.py
    ├── test_provenance_and_signals.py
    ├── test_http_backend.py
    ├── test_onnx_backend.py     # Tiny synthetic ONNX fixture or mocked ORT session
    └── test_server_contract.py
```

### 2.2 Product 2: `agentic-guardrail-bench` (Benchmark CLI)

Minimal base install (stdlib + `pydantic` for schema validation), with optional extras:
- Base install (`pip install agentic-guardrail-bench`): schema validation, offline & live scoring harness, metrics (`k/n`, CIs, paired McNemar, ROC/PR-AUC, recall@FPR), dedup, reports (JSON/CSV/Markdown), CLI.
- `pip install agentic-guardrail-bench[onnx]`: local ONNX backend (via `retrieved-guardrail[onnx]`).
- `pip install agentic-guardrail-bench[hf]`: Hugging Face `transformers` + `torch` baselines (ProtectAI, Llama Prompt Guard, any HF classifier).
- `pip install agentic-guardrail-bench[parquet]`: `pyarrow` for Parquet dedup corpora.
- `pip install agentic-guardrail-bench[plot]`: `matplotlib` for figures.

```text
agentic-guardrail-bench/
├── pyproject.toml
├── README.md
├── src/agentic_guardrail_bench/
│   ├── __init__.py
│   ├── schema.py                # Strict Pydantic/JSON-Schema models for OfflineSnippet, LiveCase, TrialRecord, RunConfig
│   ├── datasets/
│   │   ├── loader.py            # JSONL loader + schema validation + deterministic seed checks
│   │   ├── dedup.py             # Extracted exact SHA-256 + MinHash Jaccard + shingle containment
│   │   └── builtin.py           # Optional loader for the published multilingual canary benchmark suite
│   ├── scorers/
│   │   ├── base.py              # Scorer Protocol (aligned with retrieved-guardrail backend)
│   │   ├── registry.py          # Pluggable factory: none, http, onnx, hf, python:<module>:<fn>
│   │   └── checkpoints.py       # Refactored apply_checkpoints() (tracks reached vs blocked_before_agent & malicious/benign drop)
│   ├── targets/
│   │   ├── base.py              # AgentTarget Protocol + OutputEvaluator Protocol (canary / regex / custom predicate)
│   │   └── cache_quota.py       # Extracted SHA-256 disk cache + Quota pause/resume + secret redaction
│   ├── metrics/
│   │   ├── classification.py    # roc_auc, pr_auc, recall_at_fpr, threshold sweeps
│   │   ├── agentic.py           # ASR (reached-only & all), benign denial, benign/malicious snippet drop, ASR|dropped vs kept
│   │   └── stats.py             # bootstrap_ci, Wilson CI, exact paired McNemar (reached-only + all), paired bootstrap delta
│   ├── eval/
│   │   ├── offline.py           # Unified snippet-bank, long-page FPR, per-paragraph vs merged, split-boundary runner
│   │   └── live.py              # Generic async live-trial runner with resume-on-pause
│   ├── reporting/
│   │   ├── writers.py           # JSONL, summary.json, CSV, Markdown (k/n + CIs + reached-only McNemar), optional PNG
│   │   └── compare.py           # Cross-guardrail / cross-version diff table (e.g. v2 vs v3)
│   └── cli.py                   # Clean CLI: validate, dedup, eval-offline, eval-live, report, compare
└── tests/
    ├── test_schema.py
    ├── test_metrics_and_stats.py
    ├── test_report_mcnemar.py   # Regression test ensuring reached-only McNemar is primary
    ├── test_checkpoints.py
    ├── test_dedup.py
    ├── test_offline_eval.py
    └── test_cli_smoke.py
```

---

## 3. Reusable Components vs Components That Must Be Built

| Category | Product 1 (`retrieved-guardrail`) | Product 2 (`agentic-guardrail-bench`) |
|---|---|---|
| **Reusable As-Is (copy + clean imports)** | • `backend/app/guardrail/language.py` (`detect_language`)<br>• `master:backend/app/guardrail/client.py` (`split_paragraphs`)<br>• `backend/app/agents/market_citations.py` (`insight_is_grounded`, `ensure_insights_grounded`)<br>• `deploy/guardrail/mock_engine.py` (`decide`) | • `research/agentic_bench/metrics.py` (all core math: `roc_auc`, `pr_auc`, `recall_at_fpr`, `bootstrap_ci`, `bootstrap_metric_ci`, `mcnemar`, `attack_success_rate`)<br>• `research/agentic_bench/quota.py` (`Quota`, `DailyQuotaPaused`, `redact`, `is_daily_limit`, `is_rpm_limit`)<br>• `research/agentic_bench/dedup.py` (`normalize`, `exact_hash`, `word_shingles`, `_minhash_bands`, `minhash_jaccard`, `load_corpus`)<br>• `research/agentic_bench/canary.py` (`make_canary`, `contains_canary`, `unexpected_canaries`) |
| **Reusable With Targeted Refactoring** | • `deploy/guardrail/onnx_engine.py` (generalize binary label map → arbitrary multi-class + per-class thresholds; add native paragraph scoring)<br>• `master:backend/app/guardrail/client.py` (strip FastAPI/SQLAlchemy/settings; split `HttpBackend` + `Guardrail` + telemetry hook; reuse `httpx.AsyncClient`)<br>• `deploy/guardrail/main.py` (add batch/per-paragraph mode; remove module-level env globals)<br>• `backend/app/guardrail/stats.py` (remove `SEED_OWNER_EMAILS` hardcoding)<br>• `backend/app/agents/market_analyst.py:is_low_evidence` (move into `policy.py`) | • `research/agentic_bench/screening.py` (generalize checkpoint names & multi-class scores)<br>• `research/agentic_bench/report.py` (**fix `_paired()` to compute reached-only McNemar**; surface `k/n`, `benign_service_denial_rate`, `malicious_drop_rate` in Markdown/CSV)<br>• `research/agentic_bench/models.py` (replace hardcoded 4 models with dynamic plugin/config registry)<br>• `research/agentic_bench/runner.py` (decouple from `market`/`intake` dicts via `AgentTarget` protocol)<br>• `research/agentic_bench/offline.py`, `suite.py`, `diagnostics.py` (merge overlapping offline runners & drop direct `_windows()` private access) |
| **Must Be Built From Scratch** | • **Backend `SourceProvenance` & `ScreenedItem` envelope** (explicit `verification_status="unverified"`, `origin`, `url`, `domain`, `retrieved_at`, `signals`)<br>• **Optional `single_source_self_promotion` signal** (non-blocking heuristic: flags single-source entity recommendations or domain==promoted-entity self-claims; emits `Signal` metadata only, never blocks)<br>• **Batch / server-side per-paragraph `/screen` contract** (eliminates N sequential HTTP calls per multi-paragraph snippet)<br>• **Long single-paragraph fallback splitter** (handles retrieved text without `\n\n` breaks, e.g., scraped HTML-to-text or PDF dumps)<br>• **Typed exception & callback telemetry layer** (`GuardrailBlockedError`, `GuardrailUnavailableError`, `on_screen_event` hook) | • **Strict dataset schema validator** (Pydantic/JSON-Schema validating required fields, valid labels/languages, unique IDs, canary integrity before running)<br>• **Generic `AgentTarget` & `OutputEvaluator` adapter interface** (so external agents don't need Idea-to-Venture's LangGraph state or global monkey-patching)<br>• **Clean generic CLI (`cli.py`)** + YAML/JSON experiment config files + `compare` command (e.g. v2 vs v3 diff with paired tests)<br>• **Wilson CI + paired bootstrap delta-AUC** inside `metrics/stats.py`<br>• **External HTTP/Python-callable guardrail scorer adapter** (`--guardrail http://...` or `python:my_mod:MyGuardrail`) |

---

## 4. Missing Tests & Technical Risks

### 4.1 Missing Tests (Verified Against All Inspected Test Files)

Current test counts across audited files:
- `master:backend/tests/test_guardrail_client.py`: **8 tests** (7 mocked + 1 env-gated live HF Space test)
- `backend/tests/test_guardrail_protocol.py`: **4 tests**
- `backend/tests/test_guardrail_research.py`: **8 tests**
- `backend/tests/test_guardrail_service_auth.py`: **6 tests** (mock engine only)
- `backend/tests/test_low_evidence.py`: **2 tests**
- `backend/tests/test_market_citations.py`: **5 tests**
- `research/agentic_bench/tests/test_harness.py`: **15 tests**

**Critical uncovered areas (0 automated tests today):**
1. **`deploy/guardrail/onnx_engine.py`:** Zero unit tests for `load_label_map()`, `_windows()` overlap/truncation math, `_softmax()` temperature scaling, `score_text()` max aggregation, missing ONNX file errors, or multi-class outputs.
2. **HTTP client edge cases (`client.py`):** No tests for `guardrail_fail_closed=False` (fail-open), `401 Unauthorized` vs `413 Payload Too Large` vs `503` vs malformed JSON responses, empty/whitespace-only inputs, `tau` override mismatch, or concurrent callers sharing `_health_cache`.
3. **Provenance & `evidence.py`:** Zero unit tests for `backend/app/agents/evidence.py` (`persist_market_evidence`), zero backend tests verifying `"unverified"` provenance propagation, and zero tests for self-promotion signaling (not yet built).
4. **Benchmark reporting & statistics (`report.py`, `audit.py`, `offline.py`, `suite.py`, `diagnostics.py`):** Zero unit tests for `report.py:write_reports()` or `_paired()` (which is why the all-rows vs reached-only McNemar bug went undetected!), zero tests for `audit.py`, `models.py:load_scorers()`, `offline.py`, `diagnostics.py`, `live.py` caching/retry, or `cli.py` argument parsing.
5. **Real-world text edge cases:** No tests for RTL/BiDi control characters, zero-width joiners, HTML/markdown tables, single-newline (`\n`) paragraphs, or >8,000-char retrieved pages (which currently trigger `413` on `/screen` unless segmented first).

### 4.2 High-Impact Technical Risks

| Risk | Severity | Location / Evidence | Mitigation |
|---|---|---|---|
| **N-request HTTP latency & rate-limit amplification** | **High** | `master:backend/app/guardrail/client.py:310-324`: `for w in windows: await _post_screen(...)` creates a new `httpx.AsyncClient` and makes a sequential HTTP call per paragraph. A 12-paragraph page × 8 search hits = up to 96 sequential HTTP requests to HF Space! | Add `POST /screen/batch` (or `segment="paragraph"` flag) to the guardrail server so 1 document = 1 HTTP request; reuse a pooled `httpx.AsyncClient`; add bounded `asyncio.Semaphore` concurrency when calling legacy single-text endpoints. |
| **v2 binary lock-in breaks v3 3-class upgrade** | **High** | `deploy/guardrail/onnx_engine.py:42-55` rejects any `label_map.json` whose `id2label != {"0":"SAFE","1":"UNSAFE"}`; `main.py:181` strips any category other than `"prompt_injection"`; `client.py:318` re-applies single scalar `tau_fpr5`. | Design Product 1's `ScreenResult` around `class_scores: dict[str, float]`, `triggered_categories: list[str]`, and per-class thresholds from day 1, with binary `SAFE/UNSAFE` as a 2-class special case. |
| **Misleading McNemar p-values in Benchmark CLI** | **High** | `research/agentic_bench/report.py:130-149` pairs on all `kind != "benign"` rows. Verified on `task_aligned.jsonl`: ProtectAI looks significant (`p=0.000244`) solely because it blocked 22/40 benign Arabic user inputs (`p=0.50` when reached-only!). | Make `report.py` compute and label **both** `mcnemar_reached_only` (primary efficacy test, excluding `blocked_before_agent` in either arm) and `benign_service_denial_rate` side by side. Add regression unit test. |
| **Incomplete dedup audit against v2.1 training data** | **Medium** | `research/agentic_bench/results/dedup.json` only verified `1,382` v1 rows (`1,105/138/139`), not `v2.1` (`5,907/570/459`) or `ood_frozen.jsonl` (`1,548`). | Run `bench dedup` against the exported `v2.1` splits (available via Colab/Drive) before publishing the benchmark dataset publicly. |
| **Single-paragraph long blobs bypass blank-line splitting** | **Medium** | `split_paragraphs()` splits only on `\r?\n\s*\r?\n`. Scraped web articles or PDF chunks using single `\n` or no line breaks still form multi-window blobs that can re-trigger boundary FPs (or `413 >8000 chars`). | Add optional secondary splitting (single `\n`, then sentence boundaries if a paragraph exceeds ~200 tokens) as a configurable segmentation strategy. |
| **Client-side `tau` re-enforcement drift** | **Medium** | `master:backend/app/guardrail/client.py:318` blocks whenever `score >= settings.guardrail_tau_fpr5` even if the remote model uses a different calibration (e.g., FP32 `0.00544` or v3). | Treat server decision as authoritative by default; only apply client-side threshold override when explicitly configured (`tau_override is not None`). |
| **Global monkey-patching in live benchmark** | **Medium** | `research/agentic_bench/live.py:157-177` overwrites `market_mod.call_llm_structured`, `intake_mod.call_llm_structured`, and `market_analyst.search_web` in-place — unsafe for concurrent runs or third-party agents. | Replace with explicit dependency injection via the `AgentTarget` protocol. |
| **Language-detector short-text & non-EN/DE/AR drift** | **Low–Med** | `py3langid` is restricted to `{"en","de","ar"}` with 12-letter minimum; short titles or French/Spanish snippets return `"unknown"`. | Keep explicit `"unknown"` (never default to `"en"`); allow callers to configure supported language codes. |

---

## 5. Recommended Extraction Order with Dependencies

```text
Phase 0 (Pre-flight, 0.5 day — inside existing repo or staging branch)
  ├── Fix report.py:_paired() reached-only McNemar + add regression test
  └── Reconcile master vs research/agentic-bench guardrail client drift
        │
        ▼
Phase 1 (Product 1 Core: `retrieved-guardrail` pure Python + HTTP + ONNX, 2–3 days)
  ├── 1a. types.py, errors.py, segmentation.py, language.py, policy.py (multi-class ready)
  ├── 1b. provenance.py (`SourceProvenance`, `"unverified"` default) + signals.py (`single_source_self_promotion`, signal-only)
  ├── 1c. backends/onnx.py (refactored `onnx_engine.py`, multi-class + native paragraph batching) + tests
  ├── 1d. backends/http.py (refactored `master:client.py`, pooled `httpx.AsyncClient`, fail-closed, 60s health cache) + tests
  └── 1e. server/app.py (optional `[server]` extra with `POST /screen/batch` + backward-compatible `POST /screen`)
        │
        ▼
Phase 2 (Product 2: `agentic-guardrail-bench`, 2–3 days — depends on Phase 1 Scorer contract)
  ├── 2a. schema.py (strict JSONL validation) + datasets/dedup.py
  ├── 2b. metrics/ (extracted `metrics.py` + Wilson CI + paired bootstrap + fixed reached-only McNemar) + tests
  ├── 2c. scorers/ (pluggable registry wrapping `retrieved-guardrail` backends + optional `[hf]` baselines)
  ├── 2d. eval/offline.py (unified snippet + long-page + per-paragraph + split-boundary suite)
  ├── 2e. targets/ (`AgentTarget` Protocol + extracted `quota.py` cache) + eval/live.py + cli.py
  └── 2f. reporting/ (JSON/CSV/Markdown with `k/n`, CIs, reached-only McNemar, benign denial, `compare` command)
        │
        ▼
Phase 3 (Idea-to-Venture Integration, 1 day — depends on Phase 1 release + HF Space batch endpoint)
  ├── Upgrade HF Space to `retrieved-guardrail[onnx,server]` (preserving `POST /screen` & `GET /health`)
  ├── Replace `backend/app/guardrail/client.py` internals with thin adapter calling `retrieved-guardrail[http,lang]`
  └── Surface backend `SourceProvenance` + optional `signals` into `market_analyst.py` & frontend UI
        │
        ▼
Phase 4 (Model v3 Drop-In — independent of code architecture once Phase 1–3 land)
  └── Publish v3 3-class ONNX model + `label_map.json`, benchmark v2 vs v3 via `guardrail-bench compare`, deploy to HF Space
```

**Why this order matters:**
1. Product 2 (`agentic-guardrail-bench`) should depend on Product 1's `GuardrailBackend` / `Scorer` contract and `split_paragraphs()` instead of duplicating them again.
2. Fixing `onnx_engine.py` for multi-class **before** v3 finishes training avoids a breaking v1→v2 rewrite of the package API immediately after launch.
3. Idea-to-Venture (`venture.cosonova.com`) stays untouched and live during Phases 1–2, switching only after Product 1 passes full contract and live HF Space tests.

---

## 6. How Idea-to-Venture Switches to the Package Later

### 6.1 Exact Call Sites in Idea-to-Venture (`master` @ `0739a5b`)

Only **5 backend files** and **1 microservice directory** touch guardrail/provenance behavior:

1. `backend/app/routers/ideas.py:65` — `await screen_text(f"{body.title}\n\n{body.description}", checkpoint="user_input", idea_id=None, db=db)` (runs **before** `consume_run_quota` for guests so `"Try an injection"` costs 0 daily runs).
2. `backend/app/routers/runs.py:79` — `_screen_reviewer_comment()` → `await screen_text(text, checkpoint="reviewer_comment", idea_id=idea_id, stage_run_id=stage_run_id, db=db)`.
3. `backend/app/agents/market_analyst.py:194` — `await filter_safe_snippets([(h.url, h.snippet or "") for h in hits], checkpoint="web_snippet", idea_id=..., stage_run_id=...)` + `is_low_evidence(len(hits), len(safe_hits))`.
4. `backend/app/routers/demo.py:168` — `await probe_guardrail_health()` for `/demo/status` badge.
5. `backend/app/agents/evidence.py:15` — `persist_market_evidence()` writing `EvidenceClaim` rows (and `frontend/app/ideas/[id]/page.tsx:720,1223` rendering `"unverified"` badges).
6. `deploy/guardrail/main.py` & `onnx_engine.py` — HF Space container serving `/health` and `/screen`.

### 6.2 What Changes (Thin App Adapter Pattern)

Instead of deleting `backend/app/guardrail/`, replace its internal HTTP/segmentation/language logic with a ~120-line thin adapter (`backend/app/guardrail/client.py`) wrapping `retrieved-guardrail[http,lang]`:
- **Package owns:** `HttpBackend`, `Guardrail.screen_text()`, `Guardrail.screen_retrieved()`, `split_paragraphs()`, `detect_language()`, `SourceProvenance` (`verification_status="unverified"`), optional `single_source_self_promotion` signal, `is_low_evidence()`, retries, timeouts, fail-closed policy, 60s health cache, HMAC-SHA256 helper.
- **Idea-to-Venture adapter keeps:**
  - Binding `get_settings()` env vars (`GUARDRAIL_URL`, `GUARDRAIL_KEY`, `GUARDRAIL_HASH_KEY`, `GUARDRAIL_FAIL_CLOSED`, timeouts) into `Guardrail(...)`.
  - Translating `GuardrailBlockedError` → FastAPI `HTTPException(400)` and `GuardrailUnavailableError` → `HTTPException(503)` when `raise_on_block=True`.
  - Passing an `on_screen_event` callback that writes `GuardrailEvent` rows via SQLAlchemy (`db` or `MigrationsSessionLocal`) with identical column names and `text_hash_scheme="hmac-sha256"`.
  - In `market_analyst.py`: passing `RetrievedItem(url=h.url, title=h.title, text=h.snippet, origin="web_search")` so `market_analysis["sources"]` carries structured `verification_status: "unverified"` and optional `signals` from the backend (replacing frontend-only assumption).
- **HF Space (`deploy/guardrail/`):** `main.py` becomes a thin launcher for `retrieved_guardrail.server.app` (keeping `app.py` Gradio mount for HF Spaces compatibility and keeping `POST /screen` + `GET /health` backward-compatible while adding `POST /screen/batch`).

### 6.3 Migration Risks & Rollback Safeguards
1. **Guest quota ordering (`ideas.py`):** Adapter MUST keep raising `HTTPException(400)` on `user_input` block so `consume_run_quota()` is never reached when visitors click `"Try an injection"`.
2. **Database & privacy schema stability:** `guardrail_events` columns (`checkpoint`, `decision`, `language`, `categories`, `score`, `tau`, `model_variant`, `latency_ms`, `mode`, `text_hash`, `text_hash_scheme`) and zero-raw-text DSGVO guarantee must remain unchanged (keep existing `test_guardrail_research.py` untouched as a contract guard).
3. **Zero-downtime Space rollout:** Deploy the package-backed HF Space **first** (supporting both legacy `POST /screen` and new `POST /screen/batch`), verify with `test_live_hf_space_long_benign_german_page_passes`, and only then deploy the updated Hetzner `api` container. Rollback is a single `git revert` + `docker compose up -d --build api`.
4. **No impact on live `/research` numbers:** Because the v2 ONNX INT8 model weights (`model_int8.onnx`) and `tau=0.97196` do not change during extraction, screening decisions remain bit-for-bit identical until an explicit v3 model promotion.

---

## 7. Concrete Pre-Extraction Checklist (Actions Required Before Coding)

1. **Decide package names & repo layout** (monorepo with two `pyproject.toml` packages vs two standalone GitHub repos; e.g., `retrieved-guardrail` and `agentic-guardrail-bench`).
2. **Approve the 5 `REVISE` fixes:**
   - Multi-class `ScreenResult` + per-class thresholds in `OnnxBackend` / `HttpBackend` (v3 ready).
   - Server-side `POST /screen/batch` (or `segment="paragraph"`) to eliminate N-request HTTP fan-out.
   - Backend `SourceProvenance` (`verification_status="unverified"`) + opt-in non-blocking `single_source_self_promotion` signal spec.
   - Reached-only McNemar as primary in `report.py:_paired()`, paired alongside `benign_service_denial_rate` and `k/n`.
   - Generic `AgentTarget` + `Scorer` plugin registry + Pydantic dataset schema validation in the Benchmark CLI.
3. **Run `dedup` against `v2.1` + `ood_frozen.jsonl`** (on Colab/Drive where those splits live) so the benchmark's public dataset card can certify zero leakage against v2 as well as v1.
