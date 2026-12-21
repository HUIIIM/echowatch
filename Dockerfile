# EchoWatch - single-host listening stack (CLI + MCP + dashboard).
#
# Build:  docker build -t echowatch .
# Run:    docker compose up -d                 # dashboard on :8321
#         docker compose run --rm cli stats    # one-off CLI commands
#
# Installs the core package plus the `web` and `mcp` optional groups.
# The `render` group (Playwright) is deliberately NOT baked in: it needs
# browser binaries and roughly triples the image size. Add it in a
# derived image if you collect JS-heavy seed pages (docs/operations.md).
# Pinned by digest (python:3.12-slim as of 2026-10-26); Dependabot's docker ecosystem bumps it.
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e

LABEL org.opencontainers.image.title="EchoWatch" \
      org.opencontainers.image.description="The open-source listening system your AI agent can call." \
      org.opencontainers.image.source="https://github.com/HUIIIM/echowatch" \
      org.opencontainers.image.licenses="MIT"

# ECHOWATCH_ALLOW_OPEN_BIND: inside the container the dashboard must listen on
# 0.0.0.0 to be reachable at all; the container boundary is the isolation, and
# docker-compose.yml publishes the port on 127.0.0.1 only. Outside a container,
# `echowatch serve` refuses a non-loopback bind without sign-in configured.
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    ECHOWATCH_DB_PATH=/app/data/echowatch.db \
    ECHOWATCH_ALLOW_OPEN_BIND=1

WORKDIR /app

COPY pyproject.toml README.md LICENSE NOTICE requirements-lock.txt ./
COPY src ./src
COPY configs ./configs
COPY deploy ./deploy
# Dependencies from the hashed lock file (reproducible), then the package itself without resolving.
RUN pip install --require-hashes -r requirements-lock.txt \
 && pip install --no-deps . \
 && useradd --system --uid 10001 --home-dir /app echowatch \
 && mkdir -p /app/data && chown -R echowatch /app/data

USER echowatch
VOLUME ["/app/data"]
EXPOSE 8321

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8321/healthz', timeout=4).status == 200 else 1)"

# Dashboard on all interfaces (inside the container 127.0.0.1 would be
# unreachable from the host). Override for CLI/MCP use, e.g.:
#   docker run --rm -v "$PWD/data:/app/data" echowatch echowatch stats
#   docker run -i --rm -v "$PWD/data:/app/data" echowatch echowatch-mcp
CMD ["echowatch", "serve", "--host", "0.0.0.0", "--port", "8321"]
