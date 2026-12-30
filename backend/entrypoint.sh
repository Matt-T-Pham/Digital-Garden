#!/usr/bin/env bash
set -euo pipefail

VENV_BIN="${UV_PROJECT_ENVIRONMENT:-/app/.venv}/bin"
if [[ -d "${VENV_BIN}" ]]; then
  export PATH="${VENV_BIN}:${PATH}"
fi

DB_PATH="${SQLITE_DB_PATH:-/app/data/db.sqlite3}"
LITESTREAM_CONFIG="${LITESTREAM_CONFIG:-/app/litestream.yml}"
PORT="${PORT:-8000}"
GUNICORN_WORKERS="${GUNICORN_WORKERS:-2}"
GUNICORN_THREADS="${GUNICORN_THREADS:-4}"

mkdir -p "$(dirname "${DB_PATH}")"

has_litestream_credentials() {
  [[ -n "${LITESTREAM_R2_BUCKET:-}" ]] \
    && [[ -n "${LITESTREAM_R2_ENDPOINT:-}" ]] \
    && [[ -n "${LITESTREAM_ACCESS_KEY_ID:-}" ]] \
    && [[ -n "${LITESTREAM_SECRET_ACCESS_KEY:-}" ]]
}

if [[ "${LITESTREAM_DISABLE:-false}" != "true" ]]; then
  if ! has_litestream_credentials; then
    echo "ERROR: Litestream R2 credentials are required unless LITESTREAM_DISABLE=true." >&2
    exit 1
  fi

  if [[ ! -f "${DB_PATH}" ]]; then
    echo "Database missing at ${DB_PATH}; attempting Litestream restore from R2..."
    litestream restore -if-replica-exists -config "${LITESTREAM_CONFIG}" "${DB_PATH}"
  fi
fi

python manage.py migrate --noinput
if [[ ! -f /app/staticfiles/staticfiles.json ]]; then
  python manage.py collectstatic --noinput
fi

GUNICORN_CMD="gunicorn core.wsgi:application --bind 0.0.0.0:${PORT} --workers ${GUNICORN_WORKERS} --threads ${GUNICORN_THREADS} --timeout 60 --access-logfile - --error-logfile -"

if [[ "${LITESTREAM_DISABLE:-false}" == "true" ]]; then
  echo "WARNING: LITESTREAM_DISABLE=true; starting Gunicorn without Litestream replication."
  exec ${GUNICORN_CMD}
fi

exec litestream replicate -config "${LITESTREAM_CONFIG}" -exec "${GUNICORN_CMD}"
