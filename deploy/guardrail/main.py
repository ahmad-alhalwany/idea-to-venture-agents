"""
eu-guardrail-slm screening service (HF Space / local mock)
==========================================================
Binary SAFE/UNSAFE → allow | block (category prompt_injection only).

Auth: every /screen request requires header X-Guardrail-Key == GUARDRAIL_KEY.
/health is public (Space wake + demo status probe).

Env:
  GUARDRAIL_MODE=onnx|mock
  GUARDRAIL_MODEL_VARIANT=v2_xlmr_base
  GUARDRAIL_HF_REPO=ahmadahmad123a123a/eu-guardrail-slm-onnx
  GUARDRAIL_TAU_FPR5=0.97196
  GUARDRAIL_KEY=<secret>                 required for /screen
  GUARDRAIL_MAX_INPUT_CHARS=8000
  GUARDRAIL_MODEL_CACHE=/models
  PORT=7860                              HF Spaces default
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import mock_engine

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("guardrail")

MODE = os.getenv("GUARDRAIL_MODE", "mock").strip().lower()
VARIANT = os.getenv("GUARDRAIL_MODEL_VARIANT", "v2_xlmr_base").strip()
HF_REPO = os.getenv(
    "GUARDRAIL_HF_REPO", "ahmadahmad123a123a/eu-guardrail-slm-onnx"
).strip()
TAU_ENV = os.getenv("GUARDRAIL_TAU_FPR5", "").strip()
TAU_OVERRIDE = float(TAU_ENV) if TAU_ENV else None
CACHE = Path(os.getenv("GUARDRAIL_MODEL_CACHE", "/models"))
BUNDLED_LABEL_MAP = Path(__file__).resolve().parent / "label_map.json"
GUARDRAIL_KEY = os.getenv("GUARDRAIL_KEY", "").strip()
MAX_INPUT_CHARS = int(os.getenv("GUARDRAIL_MAX_INPUT_CHARS", "8000"))
# Listen port is owned by app.py (always 7860 on Spaces). Kept for docs only.
PORT = 7860

SERVICE_VERSION = "1.1.0"
app = FastAPI(title="eu-guardrail-slm", version=SERVICE_VERSION)
_engine: Any = None
_model_id = f"mock-binary@{VARIANT}"
_model_loaded = False


class ScreenRequest(BaseModel):
    text: str = ""
    checkpoint: str = "user_input"
    language_hint: str | None = None
    protocol: str | None = Field(
        default="chunk256_stride128",
        description="Token windowing is done inside this service for ONNX mode",
    )


class ScreenResponse(BaseModel):
    """Schema-compatible response. Binary model: allow|block only; redacted_text always null."""

    decision: str
    categories: list[str]
    score: float | None = None
    redacted_text: str | None = None
    model: str
    checkpoint: str
    windows_checked: int | None = None
    tau: float | None = None


def _check_key(request: Request) -> None:
    if not GUARDRAIL_KEY:
        raise HTTPException(
            status_code=503,
            detail="GUARDRAIL_KEY not configured on server",
        )
    provided = (request.headers.get("X-Guardrail-Key") or "").strip()
    if provided != GUARDRAIL_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    """Only /screen requires X-Guardrail-Key. Gradio UI + /health stay public."""
    if request.method == "OPTIONS":
        return await call_next(request)
    path = request.url.path.rstrip("/") or "/"
    if path == "/screen":
        try:
            _check_key(request)
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return await call_next(request)


@app.on_event("startup")
def startup() -> None:
    """Load ONNX (or mock) once at process start — not on first /screen."""
    global _engine, _model_id, _model_loaded
    tau = TAU_OVERRIDE if TAU_OVERRIDE is not None else 0.97196
    if not GUARDRAIL_KEY:
        logger.warning("GUARDRAIL_KEY is empty — /screen will return 503")
    if MODE == "onnx":
        from onnx_engine import OnnxGuardrail, ensure_model_files

        logger.info("Loading ONNX INT8 at startup (CPU only, no spaces.GPU)…")
        model_dir = ensure_model_files(
            repo_id=HF_REPO,
            variant=VARIANT,
            cache_dir=CACHE,
            bundled_label_map=BUNDLED_LABEL_MAP,
        )
        _engine = OnnxGuardrail(model_dir, tau_override=TAU_OVERRIDE)
        _model_id = f"{VARIANT}/model_int8.onnx"
        _model_loaded = True
        logger.info("Guardrail mode=onnx model=%s tau=%s", _model_id, _engine.tau)
    else:
        _engine = None
        _model_id = f"mock-binary@{VARIANT}"
        _model_loaded = True
        logger.info("Guardrail mode=mock tau=%s", tau)


@app.get("/health")
def health() -> dict[str, Any]:
    tau = TAU_OVERRIDE if TAU_OVERRIDE is not None else 0.97196
    if MODE == "onnx" and _engine is not None:
        tau = float(_engine.tau)
    ready = bool(_model_loaded) and (MODE != "onnx" or _engine is not None)
    return {
        "status": "ok" if ready else "starting",
        "mode": MODE,
        "model": _model_id,
        "variant": VARIANT,
        "version": SERVICE_VERSION,
        "model_loaded": ready,
        "tau_fpr5": tau,
        "protocol": "chunk256_stride128_max",
        "labels": {"0": "SAFE", "1": "UNSAFE"},
        "key_configured": bool(GUARDRAIL_KEY),
        "max_input_chars": MAX_INPUT_CHARS,
        "ready": ready,
    }


@app.post("/screen", response_model=ScreenResponse)
def screen(body: ScreenRequest) -> ScreenResponse:
    text = body.text or ""
    if len(text) > MAX_INPUT_CHARS:
        raise HTTPException(
            status_code=413,
            detail=f"Input exceeds GUARDRAIL_MAX_INPUT_CHARS ({MAX_INPUT_CHARS})",
        )
    cp = (body.checkpoint or "user_input").lower()
    try:
        if MODE == "onnx":
            if _engine is None:
                raise RuntimeError("ONNX engine not loaded")
            result = _engine.decide(text)
        else:
            tau = TAU_OVERRIDE if TAU_OVERRIDE is not None else 0.97196
            result = mock_engine.decide(text, tau=tau)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("screen failed")
        raise HTTPException(status_code=503, detail=f"guardrail error: {exc}") from exc

    cats = [c for c in (result.get("categories") or []) if c == "prompt_injection"]
    decision = result["decision"]
    if decision not in ("allow", "block"):
        decision = "block" if cats else "allow"

    return ScreenResponse(
        decision=decision,
        categories=cats,
        score=result.get("score"),
        redacted_text=None,
        model=_model_id,
        checkpoint=cp,
        windows_checked=result.get("windows_checked"),
        tau=result.get("tau"),
    )


# Do not start a server from main.py — app.py owns the single uvicorn process.
# (A second uvicorn/demo.launch() is what caused bind conflicts on Spaces.)
