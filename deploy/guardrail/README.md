---
title: EU Guardrail SLM
emoji: 🛡️
colorFrom: gray
colorTo: green
sdk: gradio
sdk_version: 5.50.0
app_file: app.py
pinned: false
---

# eu-guardrail-slm (ONNX INT8, CPU)

Binary **SAFE / UNSAFE** prompt-injection classifier for the Idea-to-Venture demo.

| Item | Value |
|------|--------|
| Weights | [`ahmadahmad123a123a/eu-guardrail-slm-onnx`](https://huggingface.co/ahmadahmad123a123a/eu-guardrail-slm-onnx) → `v2_xlmr_base/model_int8.onnx` |
| Protocol | sliding windows `max_length=256`, `stride=128`, `chunk_aggregation=max` |
| Threshold | `tau_fpr5_int8 = 0.97196` |
| Hardware | **CPU only** (no `@spaces.GPU`) |

## What this Space exposes

- **Gradio UI at `/`** — status only (model loaded, variant, version). **No text box / no public inference.**
- **`GET /health`** — public JSON (demo probe + wake)
- **`POST /screen`** — requires header `X-Guardrail-Key` (401 without it; 413 if over max length)

## Files to upload to this Gradio Space

Upload **only** these (from `deploy/guardrail/` in the app repo):

```text
app.py
main.py
mock_engine.py
onnx_engine.py
label_map.json
requirements.txt
README.md
```

Do **not** upload `Dockerfile` to the Gradio Space (it is for other hosts only).  
Do **not** set `sdk: docker`.

## Space secrets / variables

| Name | Type | Example |
|------|------|---------|
| `GUARDRAIL_KEY` | **Secret** | long random string (shared with Hetzner API) |
| `GUARDRAIL_MODE` | variable | `onnx` |
| `GUARDRAIL_MODEL_VARIANT` | variable | `v2_xlmr_base` |
| `GUARDRAIL_TAU_FPR5` | variable | `0.97196` |
| `GUARDRAIL_HF_REPO` | variable | `ahmadahmad123a123a/eu-guardrail-slm-onnx` |
| `GUARDRAIL_MAX_INPUT_CHARS` | variable | `8000` |

The model loads **once at startup** (FastAPI startup in `main.py`), not on the first `/screen` call. Free Spaces may sleep; the first wake can take a few minutes while weights download/load — the Hetzner demo treats that as fail-closed / “warming up”.

## Call from Hetzner

```http
POST /screen
X-Guardrail-Key: <Space secret>
Content-Type: application/json

{"text":"...", "checkpoint":"user_input"}
```

## Local smoke (mock, no weights)

```bash
cd deploy/guardrail
pip install -r requirements.txt
set GUARDRAIL_MODE=mock
set GUARDRAIL_KEY=local-dev-key
python app.py
```

## Docker (other hosts only)

See `Dockerfile` in this folder — not used by the Hugging Face Gradio Space.
