# 24 — Guardrail: remote ONNX Space + Hetzner demo

**Choice B:** no PII in the live demo. Binary `SAFE`/`UNSAFE` only.  
Categories: `["prompt_injection"]` or `[]`. Response may still include `redacted_text: null` for schema compatibility.

## Topology

```
Hetzner CX23 (4GB)                    Hugging Face Gradio Space (CPU)
  web + api + postgres + redis  ──►  app.py + main.py  GUARDRAIL_MODE=onnx
  NO local ONNX / no guardrail ctr     sdk: gradio, app_file: app.py, secret GUARDRAIL_KEY
```

Upload to Space: `app.py`, `main.py`, `mock_engine.py`, `onnx_engine.py`, `label_map.json`, `requirements.txt`, `README.md`  
(`Dockerfile` is for other hosts only — not for this Space.)

Local/CI mock: `docker-compose.demo.local-guardrail.yml` (mode=mock only).

## Exact operating point

| Field | Value |
|-------|--------|
| Labels | `0=SAFE`, `1=UNSAFE` |
| Score | `softmax(logits)[:, 1]`, `T=1.0` |
| Threshold | `tau_fpr5_int8 = 0.97196` |
| Windows | 256 / 128 / max |
| Auth | `X-Guardrail-Key` required on `/screen`; `/health` public |

## Env — Hugging Face Gradio Space

| Variable | Value |
|----------|--------|
| `GUARDRAIL_KEY` | **Secret** — shared with Hetzner |
| `GUARDRAIL_MODE` | `onnx` |
| `GUARDRAIL_MODEL_VARIANT` | `v2_xlmr_base` |
| `GUARDRAIL_TAU_FPR5` | `0.97196` |
| `GUARDRAIL_HF_REPO` | `ahmadahmad123a123a/eu-guardrail-slm-onnx` |
| `GUARDRAIL_MAX_INPUT_CHARS` | `8000` |
| README front matter | `sdk: gradio`, `sdk_version: 5.50.0`, `colorFrom: gray`, `app_file: app.py` |

## Env — Hetzner (api)

| Variable | Value |
|----------|--------|
| `GUARDRAIL_URL` | `https://<your-space>.hf.space` |
| `GUARDRAIL_KEY` | same as Space secret |
| `GUARDRAIL_ENABLED` | `true` |
| `GUARDRAIL_FAIL_CLOSED` | `true` |
| `GUARDRAIL_CONNECT_TIMEOUT_SECS` | `5` |
| `GUARDRAIL_READ_TIMEOUT_SECS` | `60` |
| `GUARDRAIL_RETRIES` | `1` |

Do **not** set `GUARDRAIL_MODE=onnx` on the CX23 compose — there is no guardrail service in `docker-compose.demo.yml`.

## Client behaviour

- Sends `X-Guardrail-Key`
- Connect + read timeouts, **1 retry**, then fail-closed → HTTP 503
- `/demo/status` probes `GET /health` → `guardrail_status=warming_up` when the free Space is asleep

## Interview one-liner

> “Prompt-injection screening is a binary ONNX INT8 classifier on a separate HF Space; the 4GB demo host only calls it with a shared key, fail-closed, and never co-hosts the 800MB weights.”
