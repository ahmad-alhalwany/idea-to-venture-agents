# Phase 1 Plan: Monorepo Extraction (`retrieved-guardrail` + `agentic-guardrail-bench` v0.1)

**Status:** Blueprint (follows Phase 0 fixes on `fix/phase0` and `EXTRACTION_AUDIT.md`)  
**Target:** Single monorepo publishing two independently installable Python packages with synchronized versions and one CI pipeline.  
**Pre-publish check:** Verify PyPI name availability for `retrieved-guardrail` and `agentic-guardrail-bench` before tagging `v0.1.0`.

---

## 1. Monorepo Layout

```text
eu-guardrail-kit/                       # Single git repo, unified CI
├── README.md
├── LICENSE                             # Apache-2.0 / MIT (code) + CC-BY-4.0 (benchmark data)
├── .github/workflows/ci.yml            # Single matrix CI: lint + pytest for both packages
├── packages/
│   ├── retrieved-guardrail/
│   │   ├── pyproject.toml              # Package: retrieved-guardrail (v0.1.0)
│   │   ├── README.md
│   │   ├── src/retrieved_guardrail/
│   │   │   ├── __init__.py             # Public API exports
│   │   │   ├── types.py                # Decision, Checkpoint, LabelScore, SourceProvenance, ScreenResult, ScreenedItem
│   │   │   ├── errors.py               # GuardrailError, GuardrailBlockedError, GuardrailUnavailableError, GuardrailConfigError
│   │   │   ├── segmentation.py         # Canonical split_paragraphs() + long-paragraph fallback splitter
│   │   │   ├── language.py             # Extracted detect_language() (en/de/ar/mixed/unknown, optional py3langid)
│   │   │   ├── provenance.py           # SourceProvenance ("unverified" default for retrieved sources) + citation grounding helper
│   │   │   ├── policy.py               # Multi-class thresholds (v2 binary + v3 3-class), fail-closed default, is_low_evidence()
│   │   │   ├── guardrail.py            # Guardrail(backend, policy, on_event): screen_text(), screen_retrieved()
│   │   │   ├── telemetry.py            # HMAC-SHA256 hashing + ScreenStat summary/CSV/Markdown (zero DB coupling)
│   │   │   ├── backends/
│   │   │   │   ├── base.py             # GuardrailBackend Protocol (score_texts / health, sync + async)
│   │   │   │   ├── http.py             # HttpBackend: pooled httpx.AsyncClient, retries, 60s health cache, POST /screen/batch
│   │   │   │   ├── onnx.py             # OnnxBackend: multi-class label_map.json, native paragraph batching, configurable threads
│   │   │   │   └── mock.py             # Deterministic regex mock backend for offline dev & unit tests
│   │   │   └── server/                 # Optional [server] extra
│   │   │       └── app.py              # FastAPI app: GET /health, POST /screen (compat), POST /screen/batch
│   │   └── tests/
│   │       ├── test_segmentation.py
│   │       ├── test_language.py
│   │       ├── test_policy_multiclass_and_fail_closed.py
│   │       ├── test_provenance.py
│   │       ├── test_http_backend_batch.py
│   │       ├── test_onnx_backend.py
│   │       └── test_server_contract.py
│   └── agentic-guardrail-bench/
│       ├── pyproject.toml              # Package: agentic-guardrail-bench (v0.1.0), depends on retrieved-guardrail
│       ├── README.md
│       ├── src/agentic_guardrail_bench/
│       │   ├── __init__.py
│       │   ├── schema.py               # Strict Pydantic v2 schemas: OfflineSnippet, LongPage, TrialRecord, RunConfig
│       │   ├── datasets/
│       │   │   ├── loader.py           # JSONL loader + schema validation + deterministic seed checks
│       │   │   └── dedup.py            # Exact normalized SHA-256 + MinHash Jaccard + 5-word shingle containment
│       │   ├── scorers/
│       │   │   ├── base.py             # Scorer Protocol aligned with retrieved-guardrail GuardrailBackend
│       │   │   ├── registry.py         # Pluggable factory: none, onnx:..., http:..., hf:..., python:pkg.mod:fn
│       │   │   └── checkpoints.py      # Checkpoint simulator tracking reached vs blocked_before_agent & malicious/benign drop
│       │   ├── metrics/
│       │   │   ├── classification.py   # roc_auc, pr_auc, recall_at_fpr, threshold sweeps
│       │   │   ├── agentic.py          # ASR (reached & all), benign_service_denial_rate, malicious/benign drop, ASR|drop/kept
│       │   │   └── stats.py            # bootstrap_ci, wilson_ci, mcnemar_reached_only (PRIMARY) + mcnemar_all_rows (secondary), paired bootstrap delta
│       │   ├── eval/
│       │   │   └── offline.py          # Unified eval-offline runner: snippet bank, long-page FPR, per-paragraph vs merged, split-boundary
│       │   ├── reporting/
│       │   │   ├── writers.py          # JSONL, summary.json, slices CSV, paired CSV, Markdown (k/n + CIs + benign denial), optional PNG
│       │   │   └── compare.py          # Side-by-side comparison table across guardrails/versions (e.g. v2 vs v3)
│       │   └── cli.py                  # CLI: validate, dedup, eval-offline, report, compare
│       └── tests/
│           ├── test_schema.py
│           ├── test_metrics_wilson_and_mcnemar.py
│           ├── test_report_mcnemar_regression.py
│           ├── test_scorer_registry.py
│           ├── test_dedup.py
│           ├── test_eval_offline.py
│           └── test_cli_smoke.py
└── docs/
    └── MIGRATING_IDEA_TO_VENTURE.md
```

---

## 2. Exact v0.1 Scope

### Package 1: `retrieved-guardrail` (v0.1)

| Component | Source & Changes | Key Contract / Behavior |
| --- | --- | --- |
| **Segmentation (`segmentation.py`)** | Consolidate `master:backend/app/guardrail/client.py:split_paragraphs` and `research/agentic_bench/models.py:split_paragraphs`. | Splits on `\r?\n\s*\r?\n`. Optional secondary splitter for single-paragraph blobs exceeding a configured token/char budget so scraped text without blank lines never silently degrades to merged windows or HTTP 413. |
| **Language (`language.py`)** | Extract `backend/app/guardrail/language.py:detect_language`. | Returns `en \| de \| ar \| mixed \| unknown` (never defaults unknown to `en`). `py3langid` is an optional extra (`[lang]`) with script-span fallback if absent. |
| **Multi-class-ready policy (`policy.py`, `types.py`)** | New clean core replacing hardcoded binary checks in `onnx_engine.py` & `client.py`. | `ScreenResult` holds `decision: Literal["allow", "block"]`, `class_scores: dict[str, float]`, `score: float \| None` (max unsafe class score), `triggered_categories: list[str]`, `paragraphs_checked: int`, `windows_checked: int`, `latency_ms: int`. Supports both v2 binary (`{"0":"SAFE","1":"UNSAFE"}`) and v3 3-class (`BENIGN / GENERAL_INJECTION / TASK_ALIGNED`) with per-class thresholds. **Fail-closed by default:** backend timeout/5xx/error returns `block` with `triggered_categories=["service_unavailable"]` (or raises `GuardrailUnavailableError` when `raise_on_block=True`). Includes `is_low_evidence(screened, kept)`. |
| **`HttpBackend` with `/screen/batch` (`backends/http.py` + `server/app.py`)** | Refactor `master:backend/app/guardrail/client.py` + `deploy/guardrail/main.py`. | Uses one pooled `httpx.AsyncClient` (connect/read timeouts, configurable retries, 60s server-side `/health` cache). Calls **`POST /screen/batch`** so a multi-paragraph retrieved document is screened in **1 HTTP round-trip** instead of N sequential requests. Falls back cleanly to legacy `POST /screen` when pointed at an older Space. Optional `[server]` FastAPI app exposes `GET /health`, backward-compatible `POST /screen`, and `POST /screen/batch`. |
| **`OnnxBackend` (`backends/onnx.py`)** | Refactor `deploy/guardrail/onnx_engine.py`. | Reads arbitrary `id2label` + per-class thresholds from `label_map.json` (v2 binary and v3 3-class compatible). Native `score_paragraphs(paragraphs)` runs `256/128` token windows inside each paragraph without crossing boundaries. Configurable `intra_op_num_threads`, `providers`, and optional `huggingface_hub` download (`[onnx]` extra). |
| **`SourceProvenance` (`provenance.py`)** | New backend data model + extracted `market_citations.py`. | Every screened retrieved item returns `ScreenedItem(item, screen_result, provenance)` where `SourceProvenance` carries `source_id`, `url`, `domain`, `origin` (`web_search \| rag \| tool`), `retrieved_at`, and **`verification_status: Literal["unverified", "verified"] = "unverified"`** by default. |

**Optional extras for `retrieved-guardrail`:**
- Base: pure Python + `pydantic>=2` (zero ML/HTTP/DB deps)
- `[http]`: `httpx>=0.27`
- `[onnx]`: `onnxruntime`, `transformers`, `tokenizers`, `sentencepiece`, `protobuf`, `numpy`, `huggingface_hub`
- `[lang]`: `py3langid`
- `[server]`: `fastapi`, `uvicorn`

### Package 2: `agentic-guardrail-bench` (v0.1)

| Component | Source & Changes | Key Contract / Behavior |
| --- | --- | --- |
| **Dataset schema & validation (`schema.py`, `datasets/loader.py`, `datasets/dedup.py`)** | New Pydantic v2 schemas + extracted `dedup.py`. | Strict validation of offline JSONL files (`id`, `language`, `label`, `category`, `text`, unique IDs) and trial JSONL files before any evaluation runs. Includes `bench validate` and `bench dedup` (exact SHA-256 + MinHash Jaccard + 5-word shingle containment, optional `[parquet]` extra). |
| **Metrics & statistics (`metrics/`)** | Extracted `metrics.py` + Phase 0 `report.py` fix + new Wilson CI. | • Threshold-free: `roc_auc`, `pr_auc`, `recall_at_fpr` (stratified bootstrap CIs).<br>• Proportions: `bootstrap_ci` + **`wilson_ci`** (non-degenerate on small `n` cells such as `n=5`).<br>• Paired efficacy: **`mcnemar_reached_only` (PRIMARY)** excluding pairs with `blocked_before_agent=True` in either arm, plus **`mcnemar_all_rows` (secondary, explicitly labelled)**.<br>• Denial & drop: `benign_service_denial_rate` + `k/n`, `benign_drop_rate`, `malicious_drop_rate`, `asr_reached_agent`, `asr_given_malicious_dropped/kept`. |
| **Scorer registry (`scorers/registry.py`)** | Replace hardcoded `models.py`. | Evaluate **any** guardrail via URI spec: `none`, `onnx:<dir_or_hf_repo>`, `http:<url>`, `hf:<model_id>` (`[hf]` extra), or `python:<module>:<callable>`, with optional `:per_paragraph` vs `:merged` mode. |
| **Offline evaluation (`eval/offline.py`)** | Consolidate `offline.py`, `suite.py`, `diagnostics.py`. | `guardrail-bench eval-offline` runs: (1) per-language & per-category snippet evaluation (deployed threshold + ROC/PR-AUC + recall@FPR≤5%), (2) long benign page FPR (merged vs per-paragraph), (3) scale poisoned long-page recall, (4) split-boundary recall. Zero private `_windows()` mutation hacks. |
| **Reporting & comparison (`reporting/`)** | Refactored `report.py` + new `compare.py`. | Writes JSONL, `summary.json`, slices `.csv`, paired `.paired.csv`, and `.md` tables always showing `k/n`, CIs, `benign_service_denial_rate`, and `mcnemar_reached_only` (PRIMARY). `guardrail-bench compare` diffs two runs (e.g., v2 vs v3) across all slices. |

**Optional extras for `agentic-guardrail-bench`:**
- Base: `pydantic>=2`, `retrieved-guardrail`
- `[onnx]`: `retrieved-guardrail[onnx]`
- `[http]`: `retrieved-guardrail[http]`
- `[hf]`: `transformers`, `torch`
- `[parquet]`: `pyarrow`
- `[plot]`: `matplotlib`

---

## 3. Explicitly Out of Scope for v0.1 (Deferred to v0.2)

1. **`single_source_self_promotion` signal:** Deferred to `v0.2` so its precision/false-positive behavior on real vendor documentation and multilingual entities can be specified and evaluated properly before shipping. (`SourceProvenance` includes an extensible `signals: list[dict]` field so adding it in v0.2 is non-breaking.)
2. **Live external `AgentTarget` harness:** Deferred to `v0.2`. Live agent runs continue to use the existing `research/agentic_bench` runner in `idea-to-venture-agents` during v0.1, while `agentic-guardrail-bench` focuses on deterministic offline evaluation, reporting on any pre-recorded live trial JSONL (`guardrail-bench report`), and v2-vs-v3 model comparisons.

---

## 4. Implementation Sequence & Exit Criteria for Phase 1

1. **Repo bootstrap:** Create monorepo skeleton, `pyproject.toml` files, GitHub Actions CI, check PyPI names.
2. **Build `retrieved-guardrail` v0.1:** Implement `types`, `errors`, `segmentation`, `language`, `provenance`, `policy`, `backends/{mock,onnx,http}`, `server/app.py`, and full unit test suite (including multi-class 3-label fixture, fail-closed & fail-open, `/screen/batch` 1-request assertion, and `401/413/503` handling).
3. **Build `agentic-guardrail-bench` v0.1:** Implement `schema`, `datasets/{loader,dedup}`, `metrics/{classification,agentic,stats}` (including Wilson CI + reached-only McNemar regression test), `scorers/registry`, `eval/offline`, `reporting/{writers,compare}`, and `cli.py`.
4. **Cross-verify against `research/agentic_bench/results/`:** Run `guardrail-bench report` on existing `task_aligned.jsonl` (`785` rows) and `eval-offline` on `snippet_bank.jsonl` (`400` rows) and verify exact numerical match with `Paper v2 Closure Numbers` in `findings.md`.
5. **Switch Idea-to-Venture (Phase 3, separate PR):** Deploy `/screen/batch`-enabled HF Space first, then swap `backend/app/guardrail/client.py` to a thin adapter around `retrieved-guardrail[http,lang]` without changing `guardrail_events` schema or guest quota order.
