# The backend as one image for every machine it runs on: linux/arm64 (the
# Mac) and linux/arm/v7 (the 32-bit Raspberry Pi 2). Configuration comes from
# environment variables; no secrets file is copied in (see .dockerignore).

FROM python:3.14-slim AS build
ARG TARGETARCH
# 32-bit ARM has no ready-made wheels for asyncpg, uvloop and a few others, so
# they are compiled there. Everywhere else the wheels are used as they are.
RUN if [ "$TARGETARCH" = "arm" ]; then \
      apt-get update \
      && apt-get install -y --no-install-recommends build-essential \
      && rm -rf /var/lib/apt/lists/*; \
    fi
# From PyPI, not from uv's own image: that one is not published for arm/v7.
RUN pip install --no-cache-dir uv==0.11.28
WORKDIR /srv/backend
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
# Dependencies alone first: this layer is rebuilt only when the lock changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.14-slim
RUN useradd --system --no-create-home app
WORKDIR /srv/backend
COPY --from=build /srv/backend/.venv .venv
COPY alembic.ini ./
COPY migrations migrations
COPY app app
ENV PATH=/srv/backend/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
