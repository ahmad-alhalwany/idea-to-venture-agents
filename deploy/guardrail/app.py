"""
Hugging Face Gradio Space entrypoint
====================================
HF runs: python app.py  (must listen on 0.0.0.0:7860)

Single server only:
  FastAPI (/health, /screen) + Gradio status UI via gr.mount_gradio_app
  → one uvicorn.run on port 7860. Never demo.launch() (that would be a 2nd server).

Why not getenv("PORT") alone?
  On Spaces, PORT / GRADIO_SERVER_PORT can be bumped to 7861 when 7860 looks busy.
  A Gradio Space public URL expects the app on 7860 — bind that port explicitly.
"""

from __future__ import annotations

import logging
import os
import sys

# ZeroGPU: `spaces` must be imported before gradio / onnxruntime / transformers.
# Local/CI: skip when SPACE_ID is unset so `import spaces` is not required.
_ON_ZEROGPU_SPACE = bool(os.getenv("SPACE_ID"))
if _ON_ZEROGPU_SPACE:
    import spaces  # noqa: F401 — first import on Space (before gradio/onnx/transformers)
else:
    spaces = None  # type: ignore[assignment]

# Force Gradio / HF helpers to target 7860 before importing gradio.
os.environ["GRADIO_SERVER_PORT"] = "7860"
os.environ["GRADIO_SERVER_NAME"] = "0.0.0.0"
# Avoid SSR Node sidecar (can grab another port / confuse the runtime).
os.environ.setdefault("GRADIO_SSR_MODE", "false")

import gradio as gr
import uvicorn

import main as guardrail_main
from main import app as fastapi_app

logger = logging.getLogger("guardrail.app")
logging.basicConfig(level=logging.INFO, stream=sys.stdout)

LISTEN_PORT = 7860


# ZeroGPU hardware scans for @spaces.GPU at startup; never call this from /screen or /health (ONNX stays on CPU).
if _ON_ZEROGPU_SPACE:

    @spaces.GPU(duration=1)
    def _zerogpu_startup_probe() -> str:
        return "ok"

else:

    def _zerogpu_startup_probe() -> str:
        return "ok"


# Status-only Blocks — no textbox, no /screen from the browser UI
with gr.Blocks(title="eu-guardrail-slm") as demo:
    gr.Markdown(
        """
# EU Guardrail SLM
Binary **SAFE / UNSAFE** prompt-injection classifier (ONNX INT8, CPU).

This page is **status only**. Inference is available via `POST /screen` with header
`X-Guardrail-Key` (same value as the Space secret). There is no public text box.
"""
    )
    status = gr.Markdown("Loading status…")

    def _status_markdown() -> str:
        tau = (
            float(guardrail_main._engine.tau)
            if guardrail_main.MODE == "onnx" and guardrail_main._engine is not None
            else (
                guardrail_main.TAU_OVERRIDE
                if guardrail_main.TAU_OVERRIDE is not None
                else 0.97196
            )
        )
        loaded = bool(guardrail_main._model_loaded) and (
            guardrail_main.MODE != "onnx" or guardrail_main._engine is not None
        )
        return f"""
### Runtime status
| Field | Value |
|-------|--------|
| version | `{guardrail_main.SERVICE_VERSION}` |
| mode | `{guardrail_main.MODE}` |
| variant | `{guardrail_main.VARIANT}` |
| model | `{guardrail_main._model_id}` |
| model loaded | **{"yes" if loaded else "no"}** |
| tau_fpr5 | `{tau}` |
| GUARDRAIL_KEY set | {"yes" if guardrail_main.GUARDRAIL_KEY else "no"} |
| max input chars | `{guardrail_main.MAX_INPUT_CHARS}` |
| listen port | `{LISTEN_PORT}` |

**API:** `GET /health` (public) · `POST /screen` (requires `X-Guardrail-Key`)
"""

    demo.load(_status_markdown, inputs=None, outputs=status)

# Mount Gradio at "/" on the existing FastAPI app (/health + /screen stay registered).
# ssr_mode=False / mcp_server=False → no extra Node/MCP listeners.
app = gr.mount_gradio_app(
    fastapi_app,
    demo,
    path="/",
    server_name="0.0.0.0",
    server_port=LISTEN_PORT,
    ssr_mode=False,
    mcp_server=False,
)

if __name__ == "__main__":
    # Log what HF injected (diagnosis only) — we still bind 7860.
    logger.info(
        "env PORT=%r GRADIO_SERVER_PORT=%r SPACE_ID=%r → binding 0.0.0.0:%s",
        os.getenv("PORT"),
        os.getenv("GRADIO_SERVER_PORT"),
        os.getenv("SPACE_ID"),
        LISTEN_PORT,
    )
    # Exactly one server. Do not call demo.launch().
    uvicorn.run(app, host="0.0.0.0", port=LISTEN_PORT, log_level="info")
