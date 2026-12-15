"""
v2_xlmr_base INT8 ONNX inference
================================
Protocol from eu-guardrail-slm:
  - max_length=256, stride=128, chunk_aggregation=max
  - raw softmax T=1.0
  - score = probs[:, score_index]  (UNSAFE)
  - block iff score >= tau_fpr5_int8
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download, snapshot_download
from transformers import AutoTokenizer

logger = logging.getLogger(__name__)

REQUIRED_LABEL_KEYS = (
    "id2label",
    "score_index",
    "tau_fpr5_int8",
    "max_length",
    "stride",
    "chunk_aggregation",
)


@dataclass(frozen=True)
class LabelMap:
    id2label: dict[str, str]
    score_index: int
    tau_fpr5_int8: float
    temperature: float
    max_length: int
    stride: int
    chunk_aggregation: str
    onnx_file: str
    raw: dict[str, Any]


def load_label_map(path: Path) -> LabelMap:
    data = json.loads(path.read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED_LABEL_KEYS if k not in data]
    if missing:
        raise RuntimeError(f"label_map.json missing keys: {missing}")
    if data.get("chunk_aggregation") != "max":
        raise RuntimeError(
            f"Unsupported chunk_aggregation={data.get('chunk_aggregation')!r}; expected 'max'"
        )
    id2label = {str(k): str(v) for k, v in dict(data["id2label"]).items()}
    if id2label.get("0") != "SAFE" or id2label.get("1") != "UNSAFE":
        raise RuntimeError(
            f"Unexpected id2label={id2label}; expected {{'0':'SAFE','1':'UNSAFE'}}"
        )
    score_index = int(data["score_index"])
    if score_index != 1:
        raise RuntimeError(f"Unexpected score_index={score_index}; expected 1 (UNSAFE)")
    return LabelMap(
        id2label=id2label,
        score_index=score_index,
        tau_fpr5_int8=float(data["tau_fpr5_int8"]),
        temperature=float(data.get("temperature", 1.0)),
        max_length=int(data["max_length"]),
        stride=int(data["stride"]),
        chunk_aggregation=str(data["chunk_aggregation"]),
        onnx_file=str(data.get("onnx_file", "model_int8.onnx")),
        raw=data,
    )


def ensure_model_files(
    *,
    repo_id: str,
    variant: str,
    cache_dir: Path,
    bundled_label_map: Path,
) -> Path:
    """
    Download tokenizer + INT8 ONNX (+ label_map if present on Hub) into cache_dir/variant.
    Always writes/validates label_map.json (Hub preferred, else bundled).
    """
    dest = cache_dir / variant
    dest.mkdir(parents=True, exist_ok=True)

    allow = [
        f"{variant}/model_int8.onnx",
        f"{variant}/tokenizer.json",
        f"{variant}/tokenizer_config.json",
        f"{variant}/label_map.json",
        f"{variant}/special_tokens_map.json",
        f"{variant}/config.json",
    ]
    logger.info("Downloading %s from %s (INT8 + tokenizer)…", variant, repo_id)
    snapshot_download(
        repo_id=repo_id,
        allow_patterns=allow,
        local_dir=str(cache_dir),
    )

    # Prefer Hub label_map; fall back to image-bundled copy (same verified values).
    hub_lm = dest / "label_map.json"
    if hub_lm.is_file():
        logger.info("Using Hub label_map.json")
    else:
        logger.warning(
            "Hub has no %s/label_map.json yet — using bundled copy with verified values",
            variant,
        )
        hub_lm.write_text(bundled_label_map.read_text(encoding="utf-8"), encoding="utf-8")

    load_label_map(hub_lm)  # validate early

    onnx_path = dest / "model_int8.onnx"
    tok_path = dest / "tokenizer.json"
    if not onnx_path.is_file():
        # retry single-file download (some hubs layout quirks)
        hf_hub_download(
            repo_id=repo_id,
            filename=f"{variant}/model_int8.onnx",
            local_dir=str(cache_dir),
        )
    if not onnx_path.is_file() or not tok_path.is_file():
        raise RuntimeError(
            f"Missing model artifacts under {dest}: "
            f"onnx={onnx_path.is_file()} tokenizer={tok_path.is_file()}"
        )
    return dest


def _softmax(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    x = logits.astype(np.float64) / max(temperature, 1e-8)
    x = x - np.max(x, axis=-1, keepdims=True)
    e = np.exp(x)
    return e / np.sum(e, axis=-1, keepdims=True)


class OnnxGuardrail:
    def __init__(
        self,
        model_dir: Path,
        *,
        tau_override: float | None = None,
    ) -> None:
        self.model_dir = model_dir
        self.label_map = load_label_map(model_dir / "label_map.json")
        self.tau = (
            float(tau_override)
            if tau_override is not None
            else self.label_map.tau_fpr5_int8
        )
        self.tokenizer = AutoTokenizer.from_pretrained(str(model_dir), use_fast=True)
        onnx_path = model_dir / self.label_map.onnx_file
        so = ort.SessionOptions()
        so.intra_op_num_threads = 2
        so.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(onnx_path),
            sess_options=so,
            providers=["CPUExecutionProvider"],
        )
        self._input_names = [i.name for i in self.session.get_inputs()]
        self._output_name = self.session.get_outputs()[0].name
        logger.info(
            "ONNX ready variant_dir=%s tau=%.5f inputs=%s",
            model_dir,
            self.tau,
            self._input_names,
        )

    def _windows(self, text: str) -> list[dict[str, np.ndarray]]:
        enc = self.tokenizer(
            text or "",
            return_overflowing_tokens=True,
            max_length=self.label_map.max_length,
            stride=self.label_map.stride,
            truncation=True,
            padding="max_length",
            return_tensors="np",
        )
        n = int(enc["input_ids"].shape[0])
        windows: list[dict[str, np.ndarray]] = []
        for i in range(n):
            feed: dict[str, np.ndarray] = {}
            for name in self._input_names:
                if name not in enc:
                    continue
                arr = enc[name][i : i + 1]
                # ONNX exports often expect int64
                if arr.dtype == np.int32:
                    arr = arr.astype(np.int64)
                feed[name] = arr
            windows.append(feed)
        return windows or [
            {
                name: np.zeros((1, self.label_map.max_length), dtype=np.int64)
                for name in self._input_names
                if name in ("input_ids", "attention_mask", "token_type_ids")
            }
        ]

    def score_text(self, text: str) -> tuple[float, int]:
        """Return (max_unsafe_prob, windows_checked)."""
        windows = self._windows(text)
        scores: list[float] = []
        for feed in windows:
            # Drop keys the session does not expect
            ort_inputs = {k: v for k, v in feed.items() if k in self._input_names}
            out = self.session.run([self._output_name], ort_inputs)[0]
            logits = np.asarray(out)
            if logits.ndim == 1:
                logits = logits.reshape(1, -1)
            probs = _softmax(logits, temperature=self.label_map.temperature)
            scores.append(float(probs[0, self.label_map.score_index]))
        return max(scores) if scores else 0.0, len(windows)

    def decide(self, text: str) -> dict[str, Any]:
        score, n_win = self.score_text(text)
        if score >= self.tau:
            return {
                "decision": "block",
                "categories": ["prompt_injection"],
                "score": score,
                "redacted_text": None,
                "windows_checked": n_win,
                "tau": self.tau,
            }
        return {
            "decision": "allow",
            "categories": [],
            "score": score,
            "redacted_text": None,
            "windows_checked": n_win,
            "tau": self.tau,
        }
