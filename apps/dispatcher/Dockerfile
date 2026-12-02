ARG PYTHON_VERSION=3.14

FROM ghcr.io/astral-sh/uv:python${PYTHON_VERSION}-trixie

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /core

COPY pyproject.toml uv.lock ./
COPY apps/dispatcher/pyproject.toml apps/dispatcher/pyproject.toml
COPY libs/models/pyproject.toml libs/models/pyproject.toml
COPY libs/buffer/pyproject.toml libs/buffer/pyproject.toml

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package dispatcher

COPY apps/dispatcher/src apps/dispatcher/src
COPY libs/models/src libs/models/src
COPY libs/buffer/src libs/buffer/src

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package dispatcher

ENV UVICORN_HOST=0.0.0.0 \
    UVICORN_PORT=8001

ENV PATH="/core/.venv/bin:$PATH"
CMD ["python", "-m", "dispatcher"]
