FROM ghcr.io/astral-sh/uv:0.12.4@sha256:d0a6eca6c669dc7e9c51218707b8438a3d30402733d739dcc00adb3e213e8f5c AS uv

FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2 AS api-build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=0 UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
COPY data/seed.json data/models.lock.json ./data/
RUN uv sync --frozen --no-dev --no-editable --compile-bytecode

FROM node:24.19.0-bookworm-slim@sha256:a9f5f7c91a432850b2a8a7797adf5eadb6c733ceed61167806cee7ea7fbc29df AS web-build
ENV CI=true COREPACK_DEFAULT_TO_LATEST=0
RUN corepack enable && corepack prepare pnpm@11.24.0 --activate
WORKDIR /build/web
COPY web/ ./
RUN pnpm install --frozen-lockfile
ARG VITE_API_BASE_URL
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
RUN pnpm build
COPY scripts/check_bundle.mjs /build/scripts/check_bundle.mjs
RUN cd /build && node scripts/check_bundle.mjs

FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2 AS api
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HOME=/tmp
RUN groupadd --gid 10001 unipulse && useradd --uid 10001 --gid 10001 --no-create-home unipulse \
    && mkdir -p /data/documents /data/models /app \
    && chown -R 10001:10001 /data
COPY --from=api-build /app/.venv /app/.venv
WORKDIR /app
USER 10001:10001
EXPOSE 8000
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=20s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request; from unipulse.cli import settings; config=settings(); request=urllib.request.Request('http://127.0.0.1:8000/health/ready', headers={'Host': config.allowed_hosts[0]}); urllib.request.urlopen(request, timeout=15).read()"]
CMD ["sh", "-c", "umask 077; unipulse models verify && exec unipulse serve --host 0.0.0.0 --port 8000"]

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 AS caddy
RUN mkdir -p /data/caddy /config/caddy && chown -R 10001:10001 /data /config
COPY --from=web-build /build/web/dist /srv
COPY deploy/Caddyfile /etc/caddy/Caddyfile
USER 10001:10001
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8081/health/live"]
STOPSIGNAL SIGTERM
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
