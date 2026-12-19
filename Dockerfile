# syntax=docker/dockerfile:1.7
# One image for api, worker and bot (different commands). Multi-arch: amd64 + arm64.
#
# Ubuntu 24.04 ships Python 3.12 and Tesseract 5.3 with the ara/tur/eng models.
# A build behind a TLS-intercepting proxy can pass its CA as a BuildKit secret
# (--secret id=ca,src=ca.crt); it is used only during the build, never stored.

ARG UBUNTU=ubuntu:24.04

FROM ${UBUNTU} AS build
ARG UV_VERSION=0.11.32
ENV DEBIAN_FRONTEND=noninteractive
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
      python3.12 python3.12-venv ca-certificates
# uv from PyPI (pinned), in its own venv.
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; \
    python3.12 -m venv /opt/uv && /opt/uv/bin/pip install --no-cache-dir "uv==${UV_VERSION}" \
    && ln -s /opt/uv/bin/uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/bin/python3.12 \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src
# Dependencies first (cached layer), then the project itself (non-editable).
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca UV_NATIVE_TLS=1; fi; \
    uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca UV_NATIVE_TLS=1; fi; \
    uv sync --frozen --no-dev --no-editable

FROM ${UBUNTU} AS runtime
ARG VERSION=dev
LABEL org.opencontainers.image.title="hadith-check" \
      org.opencontainers.image.description="Hadith Check: retrieval-only hadith verification (API, worker, Telegram bot)" \
      org.opencontainers.image.source="https://github.com/Awsan01/hadith-check" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="${VERSION}"
ENV DEBIAN_FRONTEND=noninteractive
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
      python3.12 ca-certificates tesseract-ocr tesseract-ocr-ara tesseract-ocr-tur \
      tesseract-ocr-eng \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --create-home --shell /usr/sbin/nologin app
COPY --from=build --chown=root:root /app/.venv /app/.venv
COPY --chown=root:root alembic.ini /app/alembic.ini
COPY --chown=root:root migrations /app/migrations
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/home/app/.cache/huggingface \
    DATA_DIR=/app/data \
    OMP_THREAD_LIMIT=1
WORKDIR /app
USER 10001:10001
# Overridden per service in compose: api, worker, bot, or a one-off CLI command.
CMD ["python", "-m", "hadith_check.api"]
