# syntax=docker/dockerfile:1
# Build context is the repository root:  docker build -f apps/api/Dockerfile .
FROM python:3.12-slim AS base
ARG INSTALL_FULL=0
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 \
    HF_HOME=/models XDG_CACHE_HOME=/models TIKTOKEN_CACHE_DIR=/models/tiktoken
RUN pip install uv
WORKDIR /app
COPY apps/api/pyproject.toml ./
# Lite installs only the base dependencies. Full adds Docling + RapidOCR (several GB with models).
RUN if [ "$INSTALL_FULL" = "1" ]; then uv pip install --system -r pyproject.toml --extra full --torch-backend cpu; \
    else uv pip install --system -r pyproject.toml; fi
COPY apps/api/ ./
# Non-root runtime user; models/cache live in a dedicated writable directory.
RUN useradd --uid 10001 --create-home ingest && install -d -o ingest -g ingest /models /data/storage
USER ingest
# The default tokenizer is needed even when the worker has no outbound access.
RUN python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')"
CMD ["sh", "-c", "alembic upgrade head && (python -m app.workers.main & exec uvicorn app.main:app --host 0.0.0.0 --port 8000)"]
