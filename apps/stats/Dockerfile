ARG PYTHON_VERSION=3.14

FROM ghcr.io/astral-sh/uv:python${PYTHON_VERSION}-trixie

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /core

COPY pyproject.toml uv.lock ./
COPY apps/stats/pyproject.toml apps/stats/pyproject.toml
COPY libs/models/pyproject.toml libs/models/pyproject.toml

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package stats

COPY apps/stats/src apps/stats/src
COPY libs/models/src libs/models/src

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package stats

ENV UVICORN_HOST=0.0.0.0 \
    UVICORN_PORT=7000

ENV PATH="/core/.venv/bin:$PATH"
CMD ["python", "-m", "stats"]
