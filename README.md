# Digital Garden (`digital-garden`)

A single-tenant, read-heavy personal portfolio and digital garden built with a **Cozy-Tech** aesthetic. Engineered as a long-term proof of work prioritizing data ownership, operational simplicity, and defense-in-depth security.

## Architecture Overview

- **Backend:** Django + **Django Ninja** (Pydantic schemas, OpenAPI 3.1), managed strictly with `uv` (`pyproject.toml` and `uv.lock`).
- **Database & Backups:** SQLite stored exclusively in `backend/data/db.sqlite3` (`/app/data/db.sqlite3` in production) with `WAL` mode, `IMMEDIATE` transactions, foreign keys enforced, `FTS5` full-text search, **Litestream** continuous WAL replication to Cloudflare R2, and daily `VACUUM INTO` cold snapshots.
- **Frontend:** SvelteKit targeting Cloudflare Pages/Workers (`@sveltejs/adapter-cloudflare`) with `s-maxage` stale-while-revalidate edge caching, `openapi-typescript` type synchronization, and runtime Markdown parsing via `unified` + `remark-directive` + `isomorphic-dompurify`.
- **Security & Media:** `PublishedPostManager` (`Post.published.all()`) draft isolation on public routes, Cloudflare Zero Trust (`Cf-Access-Jwt-Assertion`) origin verification middleware on `/admin/*` and mutating `/api/*` routes, and client-side EXIF scrubbing before direct-to-R2 60-second pre-signed `PUT` uploads.

### Strict Non-Goals

- No multi-tenancy or public user accounts.
- No comments, likes, upvotes, or social sharing widgets.
- No automated third-party API scrapers.
- No distributed microservices, Django REST Framework (DRF), Celery, or `requirements.txt`.

## Recent Changes (Through Phase 3)

- **Core Schema, Draft Isolation & FTS5 Search (Phase 2):**
  - Implemented `Category`, `Tag`, `Post`, `PostTag`, and `PostMedia` with stored generated column `published_month_day` (`strftime('%m-%d', published_local_date)`), composite feed/category/on-this-day indexes, and database-level `CheckConstraint`s (`0001`–`0003`).
  - Added `PublishedPostManager` (`Post.published`) enforcing `is_draft=False` and `published_at <= now()`, plus sanitized BM25 full-text search over SQLite FTS5 `Post_Search` (`porter unicode61`) with guarded sync triggers.
  - Added `CloudflareAccessMiddleware` (`backend/core/middleware.py`) verifying RS256 `Cf-Access-Jwt-Assertion` tokens against Cloudflare's JWKS on `/admin/*` and mutating `/api/*` routes (fails closed with `403`/`503`; local bypass only when `DJANGO_DEBUG=true` and `CF_ACCESS_BYPASS_LOCAL=true`).
- **Public Read API & OpenAPI 3.1 Export (Step 3.1):**
  - Added Django Ninja read endpoints backed strictly by `Post.published`: `GET /api/posts/` (opaque keyset cursor pagination + `category`/`tag` filters, zero-N+1), `GET /api/posts/{slug}/`, `GET /api/taxonomy/`, `GET /api/on-this-day/` (leap-day-aware `MM-DD` validation), and `GET /api/search/`.
  - Exposed `/api/docs` and `/api/openapi.json` strictly when `DJANGO_DEBUG=true` (`404` in production).
- **Direct-to-R2 Upload API, EXIF Scrubber & Django Admin Bridge (Step 3.2):**
  - Added authenticated `POST /api/media/presign/` issuing 60-second S3v4 pre-signed Cloudflare R2 `PUT` URLs cryptographically bound to allowlisted image MIME types (`image/jpeg`, `image/png`, `image/webp`, `image/avif`) and exact `Content-Length` (capped by `R2_MAX_UPLOAD_BYTES`, default 20 MiB).
  - Added authenticated `POST /api/media/` persisting `PostMedia` dimensions, `BlurHash`, and strictly allowlisted exposure metadata (`CameraMetadataIn` with `extra="forbid"` rejecting GPS/serial/timestamp keys).
  - Built zero-dependency browser uploader (`backend/content/static/content/js/r2_uploader.js`) that extracts non-sensitive JPEG exposure tags, scrubs all binary EXIF/GPS/serial metadata via HTML5 Canvas, computes `4x3` Wolt BlurHash, uploads directly to R2, and inserts Markdown image syntax at the editor cursor.
  - Registered `Category`, `Tag`, `Post`, and `PostMedia` in `backend/content/admin.py` with `MarkdownR2EditorWidget` and automatic linking of unattached `PostMedia` records on post save (shared via `link_unattached_post_media()`).
- **Desktop OS Shell & Private `/studio` Writer:**
  - Wrapped routes in a persistent Cozy-Tech neo-skeuomorphic Desktop OS shell (`frontend/src/lib/os/`) with a permanent centered main window, dynamic `Snap Center` / `Snap Left` / `Snap Right` resizing, theme-reactive SVG wallpapers, `⌘K` Spotlight search, and automatic Reader Mode degradation on mobile viewports.
  - Added private Cloudflare Access-gated `/studio` authoring workspace (`frontend/src/routes/studio/`, `/api/studio/[...path]/+server.ts`, `/api/studio/*` Django Ninja routes) with live Markdown + `:::gear-loadout` preview, inline Category/Tag creation, client-side EXIF scrubbing with safe exposure telemetry extraction, and Zero-Trust CSRF protections (`Origin`, `Sec-Fetch-Site`, `Content-Type: application/json`, 1 MiB body limit, and `X-Digital-Garden-Studio: 1`).
- **Pre-Production Audit Hardening:**
  - Upgraded to `litestream/litestream:0.5.20` with canonical `v0.5` `snapshot.retention: 168h`, singular `replica:`, and dynamic `${SQLITE_DB_PATH:-/app/data/db.sqlite3}`; added `backend/core/healthcheck.py` honoring dynamic `$PORT` and `DJANGO_ALLOWED_HOSTS`.
  - Added `CDN-Cache-Control` `stale-if-error` edge headers emitted only on successful origin responses (`no-store` / `503` outage isolation), hash-mode CSP + security headers in `frontend/src/hooks.server.ts`, quote-aware `workerd` HTML sanitizer, clean canonical URLs, `CozyImage` dynamic `src` reset, and Cozy-Tech `favicon.svg`.

## Directory Layout

```text
Digital-Garden/
├── .devcontainer/
│   ├── devcontainer.json          # VS Code Dev Containers configuration
│   └── docker-compose.dev.yml     # Local Django Ninja + SvelteKit Vite containers
├── backend/
│   ├── core/
│   │   ├── api.py                 # Django Ninja OpenAPI 3.1 router (DEBUG-gated docs)
│   │   ├── healthcheck.py         # Container HEALTHCHECK honoring PORT & ALLOWED_HOSTS
│   │   ├── middleware.py          # Verifies Cf-Access-Jwt-Assertion header at origin
│   │   ├── settings.py            # SQLite WAL/IMMEDIATE, WhiteNoise, R2 & Access config
│   │   ├── tests.py               # Core settings, PRAGMA, WhiteNoise, Access & healthcheck tests
│   │   ├── urls.py                # Routes /admin/ and /api/
│   │   └── wsgi.py                # Gunicorn WSGI entrypoint
│   ├── content/
│   │   ├── management/commands/
│   │   │   ├── seed_demo_data.py  # Idempotent local demo posts, loadouts & Pillow WebP media
│   │   │   └── snapshot_db.py     # Daily SQLite VACUUM INTO cold-archive command
│   │   ├── migrations/            # Schema, CheckConstraints, and FTS5 sync triggers
│   │   ├── static/content/js/
│   │   │   └── r2_uploader.js     # Client-side EXIF scrubber, BlurHash & R2 dropzone
│   │   ├── admin.py               # Markdown editor + custom R2 upload widget hook
│   │   ├── api.py                 # Feed, On-This-Day, FTS5 search, Studio CRUD & R2 presign API
│   │   ├── managers.py            # PublishedPostManager & sanitized FTS5 search
│   │   ├── models.py              # Category, Tag, Post, PostTag, PostMedia & media linker
│   │   ├── schemas.py             # Pydantic schemas for OpenAPI 3.1 export
│   │   └── tests.py               # Model, constraint, FTS5, API, Studio, R2 & admin tests
│   ├── data/                      # Isolated SQLite directory (db.sqlite3 gitignored)
│   ├── .dockerignore              # Excludes venv, demo assets, .env*, tests & SQLite files
│   ├── Dockerfile                 # Non-root (UID 10001) uv + Litestream v0.5.20 image
│   ├── conftest.py                # Shared in-memory SQLite pytest fixture
│   ├── entrypoint.sh              # Litestream restore, migrate, collectstatic & Gunicorn
│   ├── litestream.yml             # Litestream v0.5 LTX replication to R2 (168h retention)
│   ├── manage.py
│   ├── pyproject.toml             # uv dependency manifest
│   └── uv.lock                    # Deterministic Python lockfile
├── backend-worker/
│   ├── src/
│   │   └── index.ts               # Singleton BackendContainer Durable Object & /api/health probe
│   ├── package.json               # Wrangler & TypeScript scripts for the API container Worker
│   ├── package-lock.json
│   ├── tsconfig.json
│   └── wrangler.toml              # Cloudflare Containers, Durable Objects & observability config
├── frontend/
│   ├── static/
│   │   └── favicon.svg            # Cozy-Tech Hygge favicon
│   ├── src/
│   │   ├── app.css                # Cozy-Tech Hygge/Gothic palettes, typography & 2px tokens
│   │   ├── app.d.ts               # Cloudflare Workers App.Platform ambient types
│   │   ├── app.html               # SvelteKit HTML shell + pre-paint theme initializer
│   │   ├── hooks.server.ts        # Security headers (nosniff, Referrer-Policy, X-Frame-Options)
│   │   ├── lib/
│   │   │   ├── api/
│   │   │   │   ├── client.ts      # Typed fetch wrapper derived from schema.d.ts
│   │   │   │   ├── client.test.ts # Vitest unit tests for typed API client
│   │   │   │   └── schema.d.ts    # Auto-generated by openapi-typescript from Django Ninja
│   │   │   ├── components/
│   │   │   │   ├── CozyCard.svelte      # 2px tactile card with offset shadow
│   │   │   │   ├── CozyImage.svelte     # Zero-CLS BlurHash canvas + Cloudflare srcset
│   │   │   │   ├── media.ts             # Cloudflare /cdn-cgi/image & EXIF format helpers
│   │   │   │   └── components.test.ts   # Vitest SSR & Cloudflare transform tests
│   │   │   ├── markdown/
│   │   │   │   ├── parser.ts      # unified + remark-directive + DOMPurify / workerd tokenizer
│   │   │   │   ├── parser.test.ts # Vitest XSS, workerd parity & GearLoadout SSR tests
│   │   │   │   └── GearLoadout.svelte # Interactive Cozy-Tech :::gear-loadout card
│   │   │   ├── studio/
│   │   │   │   ├── exifUpload.ts  # EXIF scrubber, safe exposure extractor & R2 uploader
│   │   │   │   ├── proxy.ts       # Studio JWT extractor, subpath allowlist & CSRF validator
│   │   │   │   ├── templates.ts   # Travel/Project/Gear Markdown templates
│   │   │   │   └── studio.test.ts # Vitest proxy CSRF, EXIF & Studio SSR tests
│   │   │   ├── os/
│   │   │   │   ├── windowManager.svelte.ts # Svelte 5 rune multi-window OS state & reconciliation
│   │   │   │   ├── windowManager.test.ts   # Vitest window manager, OS chrome & search proxy tests
│   │   │   │   ├── AppWindow.svelte        # Draggable/resizable window with Hygge/Gothic dots
│   │   │   │   ├── MenuBar.svelte          # Top OS bar (Search ⌘K, Wallpapers, Reader Mode, Theme)
│   │   │   │   ├── DesktopIcons.svelte     # Margin app icons & live taxonomy category folders
│   │   │   │   ├── Dock.svelte             # Floating open/minimized window taskbar
│   │   │   │   ├── Wallpaper.svelte        # Theme-reactive SVG/CSS Cozy-Tech wallpapers
│   │   │   │   ├── SpotlightSearch.svelte  # Instant FTS5 ⌘K search window
│   │   │   │   └── AboutView.svelte        # README.md workspace guide window
│   │   │   ├── views/
│   │   │   │   ├── TimelineView.svelte     # File Explorer timeline view (OS + Reader Mode)
│   │   │   │   ├── PostDetailView.svelte   # Document Reader view (OS + Reader Mode)
│   │   │   │   └── OnThisDayView.svelte    # Almanac view (OS + Reader Mode)
│   │   │   ├── timeline.ts        # Year/Month grouping, edge/CDN cache headers & XML
│   │   │   └── timeline.test.ts   # Vitest loader, outage isolation, hooks & XML tests
│   │   └── routes/
│   │       ├── +layout.server.ts  # Supplies live taxonomy folders to Desktop OS icons
│   │       ├── +layout.svelte     # Persistent Desktop OS shell + automatic mobile/Reader Mode
│   │       ├── +page.server.ts    # Edge-cached timeline, taxonomy filters & FTS5 search
│   │       ├── +page.svelte       # Chronological Year/Month Cozy-Tech archive
│   │       ├── studio/
│   │       │   ├── +page.server.ts # Private CF Access Studio loader
│   │       │   └── +page.svelte    # Split-pane Markdown & EXIF-scrubbed R2 editor
│   │       ├── api/
│   │       │   ├── search/+server.ts         # Edge-cached FTS5 proxy for Spotlight search
│   │       │   └── studio/[...path]/+server.ts # CSRF-hardened Zero-Trust Studio proxy
│   │       ├── posts/[slug]/
│   │       │   ├── +page.server.ts # Edge-cached post detail + runtime Markdown + OG 1200x630
│   │       │   └── +page.svelte   # Post detail view with OpenGraph tags & GearLoadout
│   │       ├── on-this-day/
│   │       │   ├── +page.server.ts # Edge-cached indexed published_month_day lookup
│   │       │   └── +page.svelte   # Historical entries matching local MM-DD
│   │       ├── rss.xml/
│   │       │   └── +server.ts     # Edge-cached RSS 2.0 syndication feed (503 outage guard)
│   │       └── sitemap.xml/
│   │           └── +server.ts     # Edge-cached XML sitemap (503 outage guard)
│   ├── cloudflare.config.ts       # Cloudflare Workers config for @sveltejs/adapter-cloudflare v10
│   ├── package.json               # SvelteKit 3, Cloudflare adapter, unified & OpenAPI tooling
│   ├── package-lock.json          # Deterministic Node.js lockfile
│   ├── tsconfig.json              # Strict TypeScript extending $app/tsconfig
│   ├── vite.config.ts             # SvelteKit 3 plugin, hash-mode CSP & Vitest config
│   └── wrangler.toml              # Wrangler CLI edge compatibility configuration
├── postman/
│   ├── digital-garden.postman_collection.json # Postman v2.1 API & Edge SSR collection
│   └── local.postman_environment.json         # Local Docker Postman environment
├── .gitignore
└── README.md
```

> **Important:** Never place `db.sqlite3` directly inside `backend/`. Production PaaS persistent volumes mount at `/app/data` (which maps to `backend/data/` locally) and must be writable by the non-root container user `appuser` (`UID 10001`).

## Prerequisites

- **Git** 2.30+
- **Docker** (Docker Engine / Docker Desktop) with **Docker Compose v2** (`docker compose version`)
- **VS Code** with the **Dev Containers** extension (`ms-vscode-remote.remote-containers`) *(optional, for IDE-integrated container development)*

## 1. Pull from the Repository & Local Configuration

### Fresh Clone

Clone the repository and check out the active integration branch (`development`):

```bash
git clone https://github.com/Matt-T-Pham/Digital-Garden.git
cd Digital-Garden
git checkout development
```

### Pull Latest Updates on an Existing Clone

To pull the latest merged changes from `development` (or test an unmerged feature branch):

```bash
git fetch origin
git checkout development
git pull --ff-only origin development
```

To inspect or test a specific feature branch before it is merged into `development`:

```bash
git fetch origin
git checkout -B feature/r2_presign_exif_uploader origin/feature/r2_presign_exif_uploader
```

If `backend/uv.lock` or `frontend/package-lock.json` changed after pulling, recreate the Docker dependency volumes when starting the stack (see `down -v` below).

### Local `.env` Configuration (Optional)

Create a root `.env` file (ignored by Git) if you want to override local defaults or test live Cloudflare R2 uploads / Cloudflare Access JWT verification:

```bash
cat <<'EOF' > .env
# Django local settings
DJANGO_DEBUG=true
DJANGO_SECRET_KEY=dev-insecure-local-key-change-in-prod
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,backend
SQLITE_DB_PATH=/workspace/backend/data/db.sqlite3

# Local Zero-Trust bypass (set to false and configure team domain + AUD to test JWT verification)
CF_ACCESS_BYPASS_LOCAL=true
CF_ACCESS_TEAM_DOMAIN=
CF_ACCESS_AUD=
# Optional defense-in-depth owner email allowlist (comma-separated) for /admin/* & /api/studio/*
CF_ACCESS_ALLOWED_EMAILS=

# Cloudflare R2 (required for live snapshot_db R2 uploads & live POST /api/media/presign/)
R2_ACCOUNT_ID=
R2_BUCKET_NAME=
R2_ACCESS_KEY_ID=
R2_SECRET_ACCESS_KEY=
R2_PUBLIC_BASE_URL=
R2_MAX_UPLOAD_BYTES=20971520
EOF
```

`.devcontainer/docker-compose.dev.yml` marks `.env` as optional (`required: false`) and provides safe local defaults (`DJANGO_DEBUG=true`, `CF_ACCESS_BYPASS_LOCAL=true`) so you can boot, run Django Admin, browse the API, and execute all unit tests without Cloudflare credentials.

## 2. Run Locally with Docker

### Option A: Docker Compose CLI (Recommended for Terminal Workflow)

Start both the `backend` (Python 3.12 + `uv` + Django Ninja on port `8000`) and `frontend` (Node 22 + Vite on port `5173`) services. The backend container automatically runs `uv sync --frozen`, applies SQLite migrations to `backend/data/db.sqlite3`, and starts Django on `0.0.0.0:8000`:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml up -d
```

Verify container health and inspect startup logs:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml ps
docker compose -f .devcontainer/docker-compose.dev.yml logs -f backend
```

Create a local Django Admin superuser (first-time setup for your local `backend/data/db.sqlite3`):

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec backend \
  uv run --no-sync python manage.py createsuperuser
```

Populate your local database with realistic dummy posts (multi-year archive, `:::gear-loadout` cards, On This Day entries for today + `02-29`, draft/future isolation fixtures) and locally generated Cozy-Tech Pillow `.webp` images + BlurHashes:

```bash
# Seed demo data & local WebP images (safe to re-run; idempotent)
docker compose -f .devcontainer/docker-compose.dev.yml exec backend \
  uv run --no-sync python manage.py seed_demo_data

# Remove seeded demo posts, media rows, and generated WebP files
docker compose -f .devcontainer/docker-compose.dev.yml exec backend \
  uv run --no-sync python manage.py seed_demo_data --clear
```

### Local Services & Available Endpoints

| Service / Endpoint | Local URL | Notes |
|---|---|---|
| **Interactive API Docs (Swagger)** | `http://localhost:8000/api/docs` | Available when `DJANGO_DEBUG=true` (`404` in production) |
| **OpenAPI 3.1 Schema** | `http://localhost:8000/api/openapi.json` | Feeds `openapi-typescript` in Phase 4 |
| **Health Check** | `http://localhost:8000/api/health` | Public liveness probe |
| **Public Read API** | `http://localhost:8000/api/posts/` | Also `/api/posts/{slug}/`, `/api/taxonomy/`, `/api/on-this-day/`, `/api/search/?q=...` |
| **Authenticated Media API** | `http://localhost:8000/api/media/presign/` | `POST` only; requires Cloudflare Access (or local bypass) + staff session + CSRF (`POST /api/media/` records `Post_Media`) |
| **Private Studio API** | `http://localhost:8000/api/studio/posts/` | All methods (including `GET` for drafts) require verified Cloudflare Access JWT (`CF_ACCESS_ALLOWED_EMAILS` optional allowlist) |
| **Django Admin & R2 Uploader** | `http://localhost:8000/admin/` | Includes `r2_uploader.js` EXIF-scrubbing dropzone on Post add/change forms |
| **SvelteKit Frontend (Cozy-Tech OS)** | `http://localhost:5173` | Permanent main window timeline (`/`), post detail (`/posts/[slug]`), `/on-this-day`, `/rss.xml`, `/sitemap.xml` |
| **Private Cozy-Tech Studio Writer** | `http://localhost:5173/studio` | Owner-only mobile/desktop editor (Travel/Project templates, live `:::gear-loadout` preview, EXIF-scrubbed R2 photo upload). Protect `/studio*` and `/api/studio*` with Cloudflare Access in production |

Stop the stack (preserving named dependency volumes and `backend/data/db.sqlite3`):

```bash
docker compose -f .devcontainer/docker-compose.dev.yml down
```

Rebuild clean dependency volumes (`.venv` and `node_modules`) after pulling lockfile updates:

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

### Backend Unit Tests (In-Memory SQLite)

Backend unit tests run automatically against a temporary **In-Memory SQLite** database (`DATABASES["default"]["TEST"]["NAME"] = ":memory:"` in `backend/core/settings.py`, plus the shared `in_memory_sqlite` fixture in `backend/conftest.py`). Running tests never mutates `backend/data/db.sqlite3`.

Note: SQLite `:memory:` databases report `PRAGMA journal_mode` as `memory` by design; file-backed `WAL` mode, `IMMEDIATE` lock contention, and `VACUUM INTO` archival are tested separately using isolated `pytest` `tmp_path` directories that are automatically deleted after each test.

Run the full Pytest suite with strict warning enforcement inside a running Docker Compose stack (37 tests across `core/tests.py` and `content/tests.py`):

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec backend \
  uv run --no-sync pytest -v -W error
```

Run a one-shot test execution without leaving containers running:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml run --rm --no-deps backend \
  sh -c "uv sync --frozen && SQLITE_DB_PATH=:memory: uv run --no-sync pytest -v -W error"
```

Run targeted test modules or Phase 3 feature suites:

```bash
# Core settings, SQLite WAL/IMMEDIATE PRAGMAs, WhiteNoise & Cloudflare Access JWT middleware
docker compose -f .devcontainer/docker-compose.dev.yml exec backend \
  uv run --no-sync pytest -v -W error core/tests.py

# Step 3.1: Public read endpoints, keyset cursor pagination, FTS5 search & OpenAPI 3.1 contract
docker compose -f .devcontainer/docker-compose.dev.yml exec backend \
  uv run --no-sync pytest -v -W error content/tests.py -k "api_posts or api_post_detail or openapi"

# Step 3.2: 60s S3v4 R2 presign, CSRF/Access/staff auth, EXIF allowlist & Django Admin dropzone
docker compose -f .devcontainer/docker-compose.dev.yml exec backend \
  uv run --no-sync pytest -v -W error content/tests.py -k "media or admin_post_editor"

# Step 1.3: SQLite VACUUM INTO cold snapshot command
docker compose -f .devcontainer/docker-compose.dev.yml exec backend \
  uv run --no-sync pytest -v -W error content/tests.py -k snapshot_db
```

### Client-Side `r2_uploader.js` Verification (Node.js in Docker)

Verify the pure JavaScript BlurHash encoder, Markdown image formatting, and cursor insertion in `backend/content/static/content/js/r2_uploader.js` using the `frontend` Node 22 container:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml run --rm --no-deps frontend \
  node -e '
    const assert = require("assert");
    const u = require("/workspace/backend/content/static/content/js/r2_uploader.js");
    const px = new Uint8ClampedArray(32 * 32 * 4).fill(180);
    assert.strictEqual(u.encodeBlurHash(px, 32, 32, 4, 3).length, 28);
    assert.strictEqual(
      u.formatMarkdownImage(u.sanitizeAltText("reef_dive-[raw].jpg"), "https://media.example.com/a.webp"),
      "![reef dive raw](https://media.example.com/a.webp)"
    );
    const ta = { value: "Hello.", selectionStart: 6, selectionEnd: 6 };
    u.insertMarkdownAtCursor(ta, "![img](https://media.example.com/a.webp)");
    assert.strictEqual(ta.value, "Hello.\n\n![img](https://media.example.com/a.webp)\n");
    console.log("r2_uploader.js checks OK");
  '
```

### Linting, Formatting, Django Deploy Checks & Static Manifest Verification

Run Ruff linting, Ruff formatting verification, migration drift detection, production deployment security checks, and WhiteNoise `collectstatic` verification:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync ruff check .
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync ruff format --check .
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync python manage.py check
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync python manage.py makemigrations --check --dry-run

# Production security check (--deploy, zero warnings allowed)
docker compose -f .devcontainer/docker-compose.dev.yml run --rm --no-deps \
  -e DJANGO_DEBUG=false \
  -e DJANGO_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" \
  -e DJANGO_ALLOWED_HOSTS=garden.example.com \
  -e SQLITE_DB_PATH=:memory: \
  backend uv run --no-sync python manage.py check --deploy --fail-level WARNING

# WhiteNoise CompressedManifestStaticFilesStorage verification (hashes r2_uploader.js)
docker compose -f .devcontainer/docker-compose.dev.yml run --rm --no-deps \
  -e DJANGO_DEBUG=false \
  -e DJANGO_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" \
  -e DJANGO_ALLOWED_HOSTS=garden.example.com \
  -e DJANGO_STATIC_ROOT=/tmp/dg-collectstatic-test \
  -e SQLITE_DB_PATH=:memory: \
  backend sh -c "uv run --no-sync python manage.py collectstatic --noinput --clear && ls -la /tmp/dg-collectstatic-test/content/js/"
```

### Live Local API Smoke Tests

With the Docker Compose stack running (`up -d`), smoke-test the live Django Ninja endpoints from your host terminal:

```bash
curl -fsS http://localhost:8000/api/health
curl -fsS http://localhost:8000/api/taxonomy/
curl -fsS http://localhost:8000/api/posts/
curl -fsS http://localhost:8000/api/on-this-day/
curl -fsS "http://localhost:8000/api/search/?q=garden"
curl -fsS http://localhost:8000/api/openapi.json | head -c 300
```

### Postman Route Testing

Import the bundled Postman Collection v2.1 and Local Environment directly into Postman:

1. Start the local Docker stack (`docker compose -f .devcontainer/docker-compose.dev.yml up -d`).
2. In Postman, click **Import** and select both `postman/digital-garden.postman_collection.json` and `postman/local.postman_environment.json`.
3. Select the **Digital Garden Local** environment in the top-right dropdown and set `admin_password` (Current Value only) to the superuser password you created with `manage.py createsuperuser`.
4. Run folders **01** and **02** for public Django Ninja endpoints, folder **03** in order (`1` -> `6`) to automatically capture Django's `csrftoken` + staff `sessionid` cookies and test `POST /api/media/presign/` & `POST /api/media/` (including negative `422` SVG MIME and GPS/serial EXIF guardrail checks), and folder **04** to verify SvelteKit `s-maxage` edge headers, OpenGraph tags, `/rss.xml`, and `/sitemap.xml`.

### Containerized Toolchain & Management Commands

Verify SQLite `WAL`/`FTS5` support and run local database maintenance commands:

```bash
# Verify SQLite FTS5 inside the backend container
docker compose -f .devcontainer/docker-compose.dev.yml exec backend \
  uv run --no-sync python -c "import sqlite3; con = sqlite3.connect(':memory:'); con.execute('CREATE VIRTUAL TABLE t USING fts5(body)'); print('SQLite + FTS5 OK:', sqlite3.sqlite_version)"

# Apply migrations & create a local cold snapshot via VACUUM INTO
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync python manage.py migrate
docker compose -f .devcontainer/docker-compose.dev.yml exec backend uv run --no-sync python manage.py snapshot_db --local-only
```

### Frontend Type-Checking, Unit Tests & OpenAPI Type Sync (Phase 4)

Once SvelteKit is scaffolded in Step 4.1, regenerate `frontend/src/lib/api/schema.d.ts` directly from Django Ninja's OpenAPI 3.1 schema (`http://backend:8000/api/openapi.json` inside Docker) and run frontend checks:

```bash
docker compose -f .devcontainer/docker-compose.dev.yml exec frontend npm run gen:types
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

Promotion path: `feature/*` or `fix/*` -> `development` -> Pull Request to `uat` -> Pull Request to `main`.

> **Branch Rulesets:** `main` and `uat` require Pull Requests, signed commits, and block deletions/force-pushes. `development` blocks deletions and force-pushes while allowing normal feature merges.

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
- [x] **Step 4.1:** SvelteKit Cloudflare Adapter & OpenAPI Type Generation (`vite.config.ts`, `cloudflare.config.ts`, `wrangler.toml`, `tsconfig.json`, `schema.d.ts`, `client.ts`)
- [x] **Step 4.2:** Runtime Markdown AST Parser & Custom Directives (`unified`, `remark-directive`, `isomorphic-dompurify`, `GearLoadout.svelte`)
- [x] **Step 5.1:** Cozy-Tech Design Tokens & Zero-CLS Media Components (`app.css`, `CozyCard.svelte`, `CozyImage.svelte`, `media.ts`, `+layout.svelte`)
- [x] **Step 5.2:** Public Routes, Edge Caching (`s-maxage`), OpenGraph Tags & `/rss.xml` / `/sitemap.xml` Syndication

## 6. Deploying 100% on Cloudflare (Workers + Cloudflare Containers)

Both the SvelteKit frontend (`frontend/`) and the Django + SQLite + Litestream backend (`backend-worker/` wrapping `backend/Dockerfile`) deploy natively inside Cloudflare (requires the **$5/mo Workers Paid** plan for Cloudflare Containers).

### R2 Buckets & Zero Trust Access

- **R2 Buckets:** Use two buckets—a private backup bucket (for example, `digital-garden-backups`) for `LITESTREAM_R2_BUCKET`, and a public media bucket (for example, `digital-garden-media` with a custom domain like `media.mattpham.garden` and CORS allowing `PUT`/`GET`/`HEAD` from `https://mattpham.garden`) for `R2_BUCKET_NAME`.
- **Zero Trust Access:** Create a **Self-hosted** Access application with **Public hostnames** protecting `/studio*`, `/api/studio*`, and `/admin*`, and copy the Team Domain and Application Audience (AUD) tag.

### Backend API Worker (`backend-worker/`)

Via **Workers Builds** (connected to `main`, root directory `/backend-worker`, build command `npm ci`, deploy command `npx wrangler deploy`) or locally with Docker + Wrangler:

1. Set all required runtime secrets under **Settings -> Variables and Secrets** (or `npx wrangler secret put <NAME>`):
   - `DJANGO_SECRET_KEY` (50+ characters)
   - `LITESTREAM_R2_BUCKET`, `LITESTREAM_R2_ENDPOINT`, `LITESTREAM_ACCESS_KEY_ID`, `LITESTREAM_SECRET_ACCESS_KEY`
   - `R2_ACCOUNT_ID`, `R2_BUCKET_NAME`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_PUBLIC_BASE_URL`
   - `CF_ACCESS_TEAM_DOMAIN`, `CF_ACCESS_AUD`, `CF_ACCESS_ALLOWED_EMAILS`
2. Deploy (`npx wrangler deploy`) and bind `api.mattpham.garden` under the Worker's **Domains -> Add domain** tab.
3. Verify `https://api.mattpham.garden/api/health` returns `{"status": "ok"}`.

### Frontend Worker (`frontend/`)

`@sveltejs/adapter-cloudflare` v10 outputs `.cloudflare/output` for Cloudflare's `cf` CLI:

1. In **Workers Builds** (connected to `main`), set root directory `/frontend`, build command `npm ci && npm run build`, and deploy command `npx cf deploy`.
2. Add `PUBLIC_API_URL` (for example, `https://api.mattpham.garden/api`) under **Settings -> Variables and Secrets**.
3. Bind `mattpham.garden` under the Worker's **Domains -> Add domain** tab.
