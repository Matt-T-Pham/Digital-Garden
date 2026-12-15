# Digital Garden (`digital-garden`)

A single-tenant, read-heavy personal portfolio and digital garden built with a **Cozy-Tech** aesthetic. Engineered as a long-term proof of work prioritizing data ownership, operational simplicity, and defense-in-depth security.

## Architecture Overview

- **Backend:** Django + **Django Ninja** (Pydantic schemas, OpenAPI 3.1), managed strictly with `uv` (`pyproject.toml` and `uv.lock`).
- **Database & Backups:** SQLite stored exclusively in `backend/data/db.sqlite3` (`/app/data/db.sqlite3` in production) with `WAL` mode, foreign keys enforced, `FTS5` full-text search, **Litestream** continuous WAL replication to Cloudflare R2, and daily `VACUUM INTO` cold snapshots.
- **Frontend:** SvelteKit targeting Cloudflare Pages/Workers (`@sveltejs/adapter-cloudflare`) with `s-maxage` stale-while-revalidate edge caching, `openapi-typescript` type synchronization, and runtime Markdown parsing via `unified` + `remark-directive` + `isomorphic-dompurify`.
- **Security & Media:** `PublishedPostManager` (`Post.published.all()`) draft isolation on public routes, Cloudflare Zero Trust (`Cf-Access-Jwt-Assertion`) origin verification middleware on `/admin/*` and mutating `/api/*` routes, and client-side EXIF scrubbing before direct-to-R2 60-second pre-signed `PUT` uploads.

### Strict Non-Goals

- No multi-tenancy or public user accounts.
- No comments, likes, upvotes, or social sharing widgets.
- No automated third-party API scrapers.
- No distributed microservices, Django REST Framework (DRF), Celery, or `requirements.txt`.

## Directory Layout

```text
Digital-Garden/
├── .devcontainer/
│   ├── devcontainer.json          # VS Code Dev Containers configuration
│   └── docker-compose.dev.yml     # Local Django Ninja + SvelteKit Vite containers
├── backend/
│   ├── core/
│   │   ├── api.py                 # Django Ninja OpenAPI 3.1 router (DEBUG-gated docs)
│   │   ├── middleware.py          # Verifies Cf-Access-Jwt-Assertion header at origin
│   │   ├── settings.py            # SQLite WAL/IMMEDIATE, WhiteNoise, R2 & Access config
│   │   ├── tests.py               # Core settings, PRAGMA, WhiteNoise, Access & API tests
│   │   ├── urls.py                # Routes /admin/ and /api/
│   │   └── wsgi.py                # Gunicorn WSGI entrypoint
│   ├── content/
│   │   ├── management/commands/
│   │   │   └── snapshot_db.py     # Daily SQLite VACUUM INTO cold-archive command
│   │   ├── migrations/            # Schema, CheckConstraints, and FTS5 sync triggers
│   │   ├── static/content/js/
│   │   │   └── r2_uploader.js     # Client-side EXIF scrubber, BlurHash & R2 dropzone
│   │   ├── admin.py               # Markdown editor + custom R2 upload widget hook
│   │   ├── api.py                 # Feed, On-This-Day, FTS5 search & R2 presign API
│   │   ├── managers.py            # PublishedPostManager & sanitized FTS5 search
│   │   ├── models.py              # Category, Tag, Post, PostTag, PostMedia
│   │   ├── schemas.py             # Pydantic schemas for OpenAPI 3.1 export
│   │   └── tests.py               # Model, constraint, FTS5, API, R2 & admin tests
│   ├── data/                      # Isolated SQLite directory (db.sqlite3 gitignored)
│   ├── .dockerignore              # Excludes venv, caches & local SQLite artifacts
│   ├── Dockerfile                 # Non-root (UID 10001) uv + Litestream v0.5.17 image
│   ├── conftest.py                # Shared in-memory SQLite pytest fixture
│   ├── entrypoint.sh              # Litestream restore, migrate, collectstatic & Gunicorn
│   ├── litestream.yml             # Streams /app/data/db.sqlite3 WAL frames to R2
│   ├── manage.py
│   ├── pyproject.toml             # uv dependency manifest
│   └── uv.lock                    # Deterministic Python lockfile
├── frontend/
│   ├── package.json               # SvelteKit, Cloudflare adapter, unified & OpenAPI tooling
│   └── package-lock.json          # Deterministic Node.js lockfile
├── .gitignore
└── README.md
```

> **Important:** Never place `db.sqlite3` directly inside `backend/`. Production PaaS persistent volumes mount at `/app/data` (which maps to `backend/data/` locally) and must be writable by the non-root container user `appuser` (`UID 10001`).

## Prerequisites

- **Git** 2.30+
- **Docker** (Docker Engine / Docker Desktop) with **Docker Compose v2** (`docker compose version`)
- **VS Code** with the **Dev Containers** extension (`ms-vscode-remote.remote-containers`) *(optional, for IDE-integrated container development)*

## 1. Download & Local Configuration

Clone the repository and switch to the active integration branch (`development`):

```bash
git clone https://github.com/Matt-T-Pham/Digital-Garden.git
cd Digital-Garden
git checkout development
```

Create a root `.env` file (ignored by Git) if you want to override local defaults or test Cloudflare R2 / Access integration:

```bash
cat <<'EOF' > .env
# Django local settings
DJANGO_DEBUG=true
DJANGO_SECRET_KEY=dev-insecure-local-key-change-in-prod
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,backend
SQLITE_DB_PATH=/workspace/backend/data/db.sqlite3

# Local Zero-Trust bypass (set to false and configure certs/audience to test JWT middleware)
CF_ACCESS_BYPASS_LOCAL=true
CF_ACCESS_TEAM_DOMAIN=
CF_ACCESS_AUD=

# Cloudflare R2 (required for Step 1.3 snapshots & Step 3.2 direct uploads)
R2_ACCOUNT_ID=
R2_BUCKET_NAME=
R2_ACCESS_KEY_ID=
R2_SECRET_ACCESS_KEY=
R2_PUBLIC_BASE_URL=
EOF
```

`.devcontainer/docker-compose.dev.yml` marks `.env` as optional (`required: false`) and provides safe local defaults so you can boot immediately without Cloudflare credentials.

## 2. Run Locally with Docker

### Option A: Docker Compose CLI (Recommended for Terminal Workflow)

Start both the `backend` (Python 3.12 + `uv`) and `frontend` (Node 22 + Vite) services:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml up -d
```

Stream container logs to verify startup:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml logs -f
```

Check service health and status:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml ps
```

Once the Django core (Step 1.2) and SvelteKit app (Step 4.1) are scaffolded, the local services will be available at:

- **Django Ninja API & OpenAPI Docs:** `http://localhost:8000/api/docs`
- **Django Admin:** `http://localhost:8000/admin/`
- **SvelteKit Dev Server:** `http://localhost:5173`

Stop the stack (preserving named dependency volumes and `backend/data/db.sqlite3`):

```bash
docker compose -f .devcontainer/docker-compose.dev.yml down
```

Rebuild clean dependency volumes (`.venv` and `node_modules`) if lockfiles change significantly:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml down -v
docker compose -f .devcontainer/docker-compose.dev.yml up -d
```

### Option B: VS Code Dev Containers

1. Open the cloned `Digital-Garden` folder in VS Code.
2. Open the Command Palette (`Ctrl+Shift+P` / `Cmd+Shift+P`) and select **Dev Containers: Reopen in Container**.
3. VS Code builds/attaches to `.devcontainer/docker-compose.dev.yml`, syncs the `uv` environment, installs the configured Python/Ruff/Svelte extensions, and forwards ports `8000` and `5173`.

## 3. Test & Verify Locally in Docker

All commands below execute inside the deterministic Docker containers without installing Python or Node globally on your host machine.

### Smoke-Test the Containerized Toolchain (Step 1.1 Verification)

Verify that `uv` synced the backend dependencies and all core Python packages import cleanly:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec backend \
  uv run --no-sync python -c "from django.conf import settings; settings.configured or settings.configure(); import django, ninja, pydantic, jwt, cryptography, boto3, PIL; print('Backend stack OK:', django.get_version(), '| Ninja:', ninja.__version__)"
```

Verify that SQLite inside the backend container supports `WAL` mode and `FTS5`:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec backend \
  uv run --no-sync python -c "import sqlite3; con = sqlite3.connect(':memory:'); con.execute('CREATE VIRTUAL TABLE t USING fts5(body)'); print('SQLite + FTS5 OK:', sqlite3.sqlite_version)"
```

Verify Node.js and the frontend toolchain (`openapi-typescript`, `vitest`, `svelte-check`):

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec frontend \
  sh -c "node -v && npx openapi-typescript --version && npx vitest --version"
```

### Backend Unit Tests (In-Memory SQLite), Linting & Management Commands

Backend unit tests run automatically against a temporary **In-Memory SQLite** database (`DATABASES["default"]["TEST"]["NAME"] = ":memory:"` in `backend/core/settings.py`, plus the shared `in_memory_sqlite` fixture in `backend/conftest.py`). Running tests never mutates `backend/data/db.sqlite3`.

Note: SQLite `:memory:` databases report `PRAGMA journal_mode` as `memory` by design; file-backed `WAL` mode, `IMMEDIATE` lock contention, and `VACUUM INTO` archival are tested separately using isolated `pytest` `tmp_path` directories that are automatically deleted after each test.

Run the full Pytest unit test suite inside a running Docker Compose stack:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync pytest -v
```

Run a one-shot test execution without leaving containers running:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml run --rm --no-deps backend \
  sh -c "uv sync --frozen && SQLITE_DB_PATH=:memory: uv run --no-sync pytest -v"
```

Run a specific test module or test case:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync pytest -v core/tests.py
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync pytest -v content/tests.py -k snapshot_db
```

Run Ruff linting, Ruff formatting verification, and Django system / production deployment checks:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync ruff check .
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync ruff format --check .
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync python manage.py check
docker compose -f .devcontainer/docker-compose.dev.yml run --rm --no-deps \
  -e DJANGO_DEBUG=false \
  -e DJANGO_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" \
  -e DJANGO_ALLOWED_HOSTS=garden.example.com \
  backend uv run --no-sync python manage.py check --deploy --fail-level WARNING
```

Run Django migrations, local cold snapshots, or management commands:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync python manage.py migrate
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync python manage.py createsuperuser
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync python manage.py snapshot_db --local-only
```

### Frontend Type-Checking, Unit Tests & OpenAPI Type Sync

Regenerate `frontend/src/lib/api/schema.d.ts` directly from Django Ninja's OpenAPI 3.1 schema (uses `http://backend:8000/api/openapi.json` inside Docker):

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec frontend npm run gen:types
```

Run SvelteKit static type checking and Vitest unit tests:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec frontend npm run check
docker compose -f .devcontainer/docker-compose.dev.yml exec frontend npm test
```

## 4. Git Branching & Promotion Workflow

This repository follows a three-tier branching strategy:

- `main` — Production-ready release branch.
- `uat` — Staging / User Acceptance Testing branch for pre-release verification.
- `development` — Primary integration branch for day-to-day work.

### Feature and Fix Branches

Always branch off `development` using structured prefixes:

- New features: `feature/<short_description>` (for example, `feature/sqlite_wal_config`)
- Bug fixes: `fix/<short_description>` (for example, `fix/fts5_update_trigger`)

Example workflow:

```bash
git checkout development
git pull origin development
git checkout -b feature/example_feature

# Commit changes, run Docker tests, then push
git push -u origin feature/example_feature
```

Promotion path: `feature/*` or `fix/*` -> `development` -> `uat` -> `main`.

## 5. Implementation Roadmap Status

- [x] **Step 1.1:** Repository & Dev Container Setup (`.gitignore`, `.devcontainer/`, `backend/pyproject.toml`, `backend/uv.lock`, `frontend/package.json`, `README.md`)
- [x] **Step 1.4:** Git Branching Setup (`main`, `uat`, `development`)
- [x] **Step 1.2:** Django Core & SQLite WAL Configuration (`backend/manage.py`, `backend/core/settings.py`, `api.py`, `urls.py`, `wsgi.py`, `tests.py`)
- [x] **Step 1.3:** Litestream Replication & Cold Snapshot Pipeline (`backend/litestream.yml`, `backend/entrypoint.sh`, `backend/Dockerfile`, `snapshot_db.py`)
- [x] **Step 2.1:** Core Taxonomy & Post Models (`Category`, `Tag`, `Post`, `PostTag`, `PostMedia`, `PublishedPostManager`, `published_month_day`)
- [x] **Step 2.2:** SQLite FTS5 Virtual Table & Sync Triggers (`0002_fts5_search.py`, `Post_Search`, guarded `post_ai`/`post_ad`/`post_au`)
- [x] **Step 2.3:** Cloudflare Access Zero-Trust Origin Middleware (`backend/core/middleware.py`, RS256 JWKS verification)
- [x] **Step 3.1:** Public Read Endpoints & OpenAPI Schema (`backend/content/schemas.py`, `backend/content/api.py`, cursor feed, taxonomy, `/api/on-this-day/`, `/api/search/`)
- [x] **Step 3.2:** Pre-Signed R2 Upload API & Client-Side EXIF Scrubber (`POST /api/media/presign/`, `POST /api/media/`, `r2_uploader.js`, `backend/content/admin.py`)
- [ ] **Phase 4:** SvelteKit Frontend, Type Sync & Runtime Markdown AST
- [ ] **Phase 5:** Cozy-Tech UI System, Edge Caching & Syndication
