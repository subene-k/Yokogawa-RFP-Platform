# Self-hosted embedding service (BAAI/bge-m3, MIT). CPU-only PyTorch (BSD-3-Clause) from the official PyTorch index;
# sentence-transformers and transformers are Apache-2.0. The ~2.3 GB model is downloaded once into the "models"
# volume on first start (not baked into the image), from the Hugging Face hub.
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_DISABLE_TELEMETRY=1 HF_HOME=/models
WORKDIR /app
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.5.1
# Versions known to work together with torch 2.5 (newer transformers releases need a newer torch).
RUN pip install "transformers==4.46.3" "sentence-transformers==3.3.1"
COPY embedder/pyproject.toml ./
COPY embedder/src ./src
RUN pip install ".[model]"
RUN useradd --system --uid 10003 --home /app embedder && mkdir -p /models && chown -R embedder /app /models
USER embedder
EXPOSE 8200
CMD ["uvicorn", "--factory", "yrfp_embedder.app:create_app", "--host", "0.0.0.0", "--port", "8200"]
