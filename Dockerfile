# The backend image: FastAPI API and worker, OCR (docTR) and CPU-only PyTorch. The same image runs locally in compose
# and on Cloud Run (phase 7). No Node, no .env: secrets come from the environment at run time.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv

# pdfium and OpenCV headless need a few shared libraries
RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    DOCPARSER_HOME=/data \
    DOCTR_CACHE_DIR=/opt/doctr \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# dependencies first, so a code change does not reinstall PyTorch
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project

# the project, installed editable: prompts/, config/ and schemas/ are found from the source path
COPY src ./src
COPY prompts ./prompts
COPY config ./config
COPY schemas ./schemas
COPY samples ./samples
COPY docs/results ./docs/results
RUN uv sync --frozen --no-dev

# the OCR model weights, fetched once at build time
RUN python -c "from docparser.ocr.engine import _predictor; _predictor()" \
    && useradd --create-home --uid 10001 docparser \
    && mkdir -p /data && chown docparser /data \
    && chmod -R a+rX /opt/doctr

USER docparser
EXPOSE 8000
CMD ["sh", "-c", "uvicorn docparser.service.api:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
