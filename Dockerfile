# Pin versions; pin image digests as well when the target platform is selected.
FROM ghcr.io/astral-sh/uv:0.9.18 AS uv
FROM python:3.12.16-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN uv sync --locked --no-dev --no-editable

FROM python:3.12.16-slim AS runtime
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEEPINVESTIGATOR_LLM_PROVIDER=mock \
    DEEPINVESTIGATOR_DOCUMENT_STORAGE=local
WORKDIR /app
RUN groupadd --system --gid 10001 app && \
    useradd --system --uid 10001 --gid app --no-create-home app && \
    mkdir -p /app/data/processed/checkpoints /app/data/corpus && \
    chown -R app:app /app/data
COPY --from=build /app/.venv /app/.venv
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).close()"]
CMD ["uvicorn", "deepinvestigator.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
