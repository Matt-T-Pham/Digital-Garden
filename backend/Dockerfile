FROM litestream/litestream:0.5.17 AS litestream

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:${PATH}" \
    DJANGO_SETTINGS_MODULE=core.settings \
    SQLITE_DB_PATH=/app/data/db.sqlite3 \
    PORT=8000

WORKDIR /app

COPY --from=litestream /usr/local/bin/litestream /usr/local/bin/litestream

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY manage.py litestream.yml entrypoint.sh ./
COPY core ./core
COPY content ./content

RUN groupadd --system --gid 10001 appuser \
    && useradd --system --uid 10001 --gid 10001 --no-log-init --create-home --home-dir /home/appuser appuser \
    && mkdir -p /app/data /app/staticfiles \
    && chmod +x /app/entrypoint.sh /app/manage.py \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"]

ENTRYPOINT ["/app/entrypoint.sh"]
