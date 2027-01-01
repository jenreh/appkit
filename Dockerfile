# ────────────────────────────  Stage 1 ─ Builder  ────────────────────────────
ARG VARIANT=3.14.11-slim-trixie@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76
FROM python:${VARIANT} AS builder

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get -y upgrade \
    && apt-get -y install --no-install-recommends postgresql-client libpq-dev unzip curl \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Pinned tool images instead of piping an installer script into a shell.
COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /uvx /usr/local/bin/
COPY --from=oven/bun:1.5.0@sha256:01967713f1169462f5d7a800801b3371a1061262bb44b9425a9049cee5d8eed8 /usr/local/bin/bun /usr/local/bin/bun
RUN ln -s /usr/local/bin/bun /usr/local/bin/bunx

# ───────────────────────────  Stage 2 ─ Runtime  ────────────────────────────
FROM builder AS final

ARG PORT=80
ARG BACKEND_PORT=3030
ENV PORT=$PORT BACKEND_PORT=$BACKEND_PORT

ENV WORK=/reflexapp
# The app runs unprivileged. Ports below 1024 (the default PORT=80) are bindable
# because Docker lowers net.ipv4.ip_unprivileged_port_start for containers; set
# PORT to 1024 or higher on platforms that do not.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --create-home --shell /usr/sbin/nologin app \
    && mkdir -p ${WORK} /cache/uv /cache/npm \
    && chown app:app ${WORK} /cache/uv /cache/npm
WORKDIR ${WORK}
USER app

# Package caches: cache mounts during the build, shared volumes at run time
# (docker-compose.yml). Without a volume these are ordinary folders.
ENV UV_CACHE_DIR=/cache/uv \
    npm_config_cache=/cache/npm \
    BUN_INSTALL_CACHE_DIR=/cache/npm/bun

COPY --chown=app:app pyproject.toml uv.lock README.md .python-version ${WORK}/
COPY --chown=app:app components ${WORK}/components

RUN --mount=type=cache,id=uv-cache-uid10001,target=/cache/uv,uid=10001,gid=10001 \
    uv sync --frozen --no-install-project --all-extras

COPY --chown=app:app alembic.ini start.sh rxconfig.py ${WORK}/
COPY --chown=app:app configuration ${WORK}/configuration
COPY --chown=app:app assets ${WORK}/assets
COPY --chown=app:app alembic ${WORK}/alembic
COPY --chown=app:app appkit_demo ${WORK}/appkit_demo

RUN --mount=type=cache,id=uv-cache-uid10001,target=/cache/uv,uid=10001,gid=10001 \
    uv sync --frozen --all-extras && \
    chmod +x ${WORK}/start.sh

EXPOSE $PORT $BACKEND_PORT

HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/ping' % os.environ['PORT'], timeout=4)"]

CMD ["./start.sh"]
