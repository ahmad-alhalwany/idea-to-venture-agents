# Optional: non-HF hosts (Fly.io, your VPS, local Docker).
# Hugging Face Gradio Space does NOT use this file — use sdk: gradio + app.py instead.
#
#   docker build -t eu-guardrail .
#   docker run --rm -p 7860:7860 -e GUARDRAIL_MODE=mock -e GUARDRAIL_KEY=local-dev-key eu-guardrail
#
# For ONNX in Docker, prefer: CMD that runs `python app.py` (same as Space).

FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py mock_engine.py onnx_engine.py label_map.json app.py ./

ENV GUARDRAIL_MODE=mock \
    GUARDRAIL_MODEL_VARIANT=v2_xlmr_base \
    GUARDRAIL_HF_REPO=ahmadahmad123a123a/eu-guardrail-slm-onnx \
    GUARDRAIL_TAU_FPR5=0.97196 \
    GUARDRAIL_MAX_INPUT_CHARS=8000 \
    GUARDRAIL_MODEL_CACHE=/models \
    HF_HOME=/models/hf_home \
    PORT=7860

RUN mkdir -p /models

EXPOSE 7860
# Same entrypoint as the Gradio Space
CMD ["python", "app.py"]
