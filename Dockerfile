# One image for the indexer, the API and the UI (different commands in docker-compose).
# Tags are pinned to minor versions; uv.lock pins every Python package exactly.
FROM python:3.12.16-slim AS base

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    FASTEMBED_CACHE=/models \
    HF_HUB_DISABLE_PROGRESS_BARS=1

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
WORKDIR /app

# 1) dependencies only (cached layer)
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --extra ui --no-install-project

# 2) project code and the source texts
COPY src ./src
COPY ui ./ui
COPY data/raw ./data/raw
COPY docs/site ./docs/site
COPY eval/questions.yaml ./eval/questions.yaml
RUN uv sync --frozen --no-dev --extra ui

# 3) bake the ONNX retrieval models into the image: no downloads at runtime
RUN uv run python -c "from aiact.retrieval.store import Store; s = Store(); s.dense; s.sparse; s.reranker"

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000 8501
CMD ["uvicorn", "aiact.api.server:app", "--host", "0.0.0.0", "--port", "8000"]
