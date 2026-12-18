"""Django settings for the Digital Garden backend."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from django.core.exceptions import ImproperlyConfigured
from django.db.backends.signals import connection_created

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
IS_TESTING = "pytest" in sys.modules


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: list[str]) -> list[str]:
    raw = os.environ.get(name)
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


def _resolve_secret_key(raw_key: str, *, debug: bool, is_testing: bool) -> str:
    if not raw_key:
        if debug or is_testing:
            return "dev-and-test-only-ephemeral-secret-key-do-not-use-in-production-0123456789"
        raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is false.")
    if not debug and not is_testing:
        if len(raw_key) < 50 or len(set(raw_key)) < 5 or raw_key.startswith("django-insecure-"):
            raise ImproperlyConfigured(
                "DJANGO_SECRET_KEY must be at least 50 characters with >=5 unique characters "
                "and must not use the 'django-insecure-' prefix in production."
            )
    return raw_key


DEBUG = _env_bool("DJANGO_DEBUG", default=False)

SECRET_KEY = _resolve_secret_key(
    os.environ.get("DJANGO_SECRET_KEY", ""),
    debug=DEBUG,
    is_testing=IS_TESTING,
)

ALLOWED_HOSTS = _env_list(
    "DJANGO_ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1", "backend"] if (DEBUG or IS_TESTING) else [],
)

CSRF_TRUSTED_ORIGINS = _env_list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "content",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "core.middleware.CloudflareAccessMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "core.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "core.wsgi.application"


def _is_in_memory_sqlite(raw_path: str) -> bool:
    return raw_path == ":memory:" or "mode=memory" in raw_path


def _resolve_sqlite_db_name(raw_path: str) -> str | Path:
    if _is_in_memory_sqlite(raw_path):
        return raw_path
    resolved = Path(raw_path)
    if resolved.resolve().parent == BASE_DIR.resolve():
        raise ImproperlyConfigured(
            "SQLITE_DB_PATH must not reside directly in backend/; use backend/data/db.sqlite3."
        )
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


SQLITE_DB_PATH = _resolve_sqlite_db_name(
    os.environ.get("SQLITE_DB_PATH", str(DATA_DIR / "db.sqlite3"))
)

SQLITE_INIT_COMMAND = (
    "PRAGMA journal_mode = WAL;"
    "PRAGMA synchronous = NORMAL;"
    "PRAGMA foreign_keys = ON;"
    "PRAGMA busy_timeout = 5000;"
)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": SQLITE_DB_PATH,
        "CONN_MAX_AGE": 0 if (DEBUG or IS_TESTING) else 60,
        "CONN_HEALTH_CHECKS": True,
        "TEST": {
            "NAME": ":memory:",
        },
        "OPTIONS": {
            "timeout": 5,
            "transaction_mode": "IMMEDIATE",
            "init_command": SQLITE_INIT_COMMAND,
        },
    }
}


def configure_sqlite_connection(sender: Any, connection: Any, **kwargs: Any) -> None:
    """Enforce WAL mode, foreign keys, synchronous=NORMAL, and 5s busy timeout on SQLite."""
    if connection.vendor != "sqlite":
        return
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA journal_mode = WAL;")
        cursor.execute("PRAGMA synchronous = NORMAL;")
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.execute("PRAGMA busy_timeout = 5000;")


connection_created.connect(
    configure_sqlite_connection,
    dispatch_uid="core.configure_sqlite_connection",
)

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
if IS_TESTING and "DJANGO_STATIC_ROOT" not in os.environ:
    STATIC_ROOT = Path(tempfile.gettempdir()) / "dg-test-staticfiles"
    STATIC_ROOT.mkdir(parents=True, exist_ok=True)
else:
    STATIC_ROOT = Path(os.environ.get("DJANGO_STATIC_ROOT", str(BASE_DIR / "staticfiles")))

WHITENOISE_USE_FINDERS = DEBUG or IS_TESTING

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if (DEBUG or IS_TESTING)
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        ),
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Production HTTPS, proxy, and cookie security settings (behind Cloudflare / PaaS TLS termination)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = _env_bool(
    "DJANGO_SECURE_SSL_REDIRECT",
    default=(not DEBUG and not IS_TESTING),
)
SECURE_REDIRECT_EXEMPT = [r"^api/health$"]
SECURE_HSTS_SECONDS = int(
    os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "0" if DEBUG else "31536000")
)
SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool(
    "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS",
    default=not DEBUG,
)
SECURE_HSTS_PRELOAD = _env_bool("DJANGO_SECURE_HSTS_PRELOAD", default=not DEBUG)

# Cloudflare R2 object storage settings (used by cold snapshots & direct media uploads)
R2_ACCOUNT_ID = os.environ.get("R2_ACCOUNT_ID", "")
R2_BUCKET_NAME = os.environ.get("R2_BUCKET_NAME", "")
R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID", "")
R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY", "")
R2_PUBLIC_BASE_URL = os.environ.get("R2_PUBLIC_BASE_URL", "").rstrip("/")
R2_ENDPOINT_URL = os.environ.get(
    "R2_ENDPOINT_URL",
    f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com" if R2_ACCOUNT_ID else "",
)
R2_MAX_UPLOAD_BYTES = int(os.environ.get("R2_MAX_UPLOAD_BYTES", str(20 * 1024 * 1024)))

# Cloudflare Zero Trust (Access) origin verification settings
CF_ACCESS_TEAM_DOMAIN = os.environ.get("CF_ACCESS_TEAM_DOMAIN", "").rstrip("/")
CF_ACCESS_AUD = os.environ.get("CF_ACCESS_AUD", "")
CF_ACCESS_ALLOWED_EMAILS: tuple[str, ...] = tuple(
    email.strip().lower()
    for email in os.environ.get("CF_ACCESS_ALLOWED_EMAILS", "").split(",")
    if email.strip()
)
CF_ACCESS_BYPASS_LOCAL = DEBUG and _env_bool("CF_ACCESS_BYPASS_LOCAL", default=False)
