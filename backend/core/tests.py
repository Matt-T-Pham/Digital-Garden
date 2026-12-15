"""Unit tests for Django core settings, SQLite PRAGMAs/IMMEDIATE, WhiteNoise, and Ninja API."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, connection
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.test import Client, override_settings

from core.settings import (
    _env_bool,
    _env_list,
    _resolve_secret_key,
    _resolve_sqlite_db_name,
)
from core.wsgi import application


def test_sqlite_database_isolated_in_data_directory() -> None:
    """Default SQLite path must reside inside backend/data/ and test DB must use :memory:."""
    default_db_path = Path(_resolve_sqlite_db_name(str(settings.DATA_DIR / "db.sqlite3"))).resolve()
    assert default_db_path.parent == (settings.BASE_DIR / "data").resolve()
    assert default_db_path.name == "db.sqlite3"
    assert default_db_path.parent != settings.BASE_DIR.resolve()

    if settings.SQLITE_DB_PATH != ":memory:" and "mode=memory" not in str(settings.SQLITE_DB_PATH):
        configured_path = Path(settings.SQLITE_DB_PATH).resolve()
        assert configured_path.parent == (settings.BASE_DIR / "data").resolve()

    assert settings.DATABASES["default"]["TEST"]["NAME"] == ":memory:"
    assert settings.DATABASES["default"]["OPTIONS"]["transaction_mode"] == "IMMEDIATE"


def test_resolve_sqlite_db_name_rejects_backend_root() -> None:
    """Placing db.sqlite3 directly in backend/ must fail fast with ImproperlyConfigured."""
    with pytest.raises(ImproperlyConfigured, match="must not reside directly in backend/"):
        _resolve_sqlite_db_name(str(settings.BASE_DIR / "db.sqlite3"))


def test_resolve_sqlite_db_name_allows_in_memory() -> None:
    """In-memory SQLite specifications are accepted without touching the filesystem."""
    assert _resolve_sqlite_db_name(":memory:") == ":memory:"
    uri = "file:testdb?mode=memory&cache=shared"
    assert _resolve_sqlite_db_name(uri) == uri


def test_resolve_secret_key_enforces_production_strength() -> None:
    """Production mode rejects empty, short, low-entropy, or django-insecure- secret keys."""
    with pytest.raises(ImproperlyConfigured, match="must be set"):
        _resolve_secret_key("", debug=False, is_testing=False)

    with pytest.raises(ImproperlyConfigured, match="at least 50 characters"):
        _resolve_secret_key("too-short-secret", debug=False, is_testing=False)

    with pytest.raises(ImproperlyConfigured, match=">=5 unique characters"):
        _resolve_secret_key("a" * 60, debug=False, is_testing=False)

    with pytest.raises(ImproperlyConfigured, match="django-insecure-"):
        _resolve_secret_key(
            "django-insecure-0123456789abcdefghijklmnopqrstuvwxyz0123456789",
            debug=False,
            is_testing=False,
        )

    strong_key = "prod-key-0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    assert _resolve_secret_key(strong_key, debug=False, is_testing=False) == strong_key
    assert len(_resolve_secret_key("", debug=True, is_testing=False)) >= 50
    assert len(_resolve_secret_key("", debug=False, is_testing=True)) >= 50


def test_env_helpers_parse_booleans_and_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    """Environment parsing helpers handle whitespace, case, and fallbacks accurately."""
    monkeypatch.delenv("DG_TEST_BOOL", raising=False)
    assert _env_bool("DG_TEST_BOOL", default=True) is True
    assert _env_bool("DG_TEST_BOOL", default=False) is False

    for truthy in ("1", "true", "TRUE", " yes ", "On"):
        monkeypatch.setenv("DG_TEST_BOOL", truthy)
        assert _env_bool("DG_TEST_BOOL") is True

    for falsy in ("0", "false", "no", "off", ""):
        monkeypatch.setenv("DG_TEST_BOOL", falsy)
        assert _env_bool("DG_TEST_BOOL", default=True) is False

    monkeypatch.delenv("DG_TEST_LIST", raising=False)
    assert _env_list("DG_TEST_LIST", default=["a"]) == ["a"]

    monkeypatch.setenv("DG_TEST_LIST", " localhost , 127.0.0.1 , , backend ")
    assert _env_list("DG_TEST_LIST", default=[]) == ["localhost", "127.0.0.1", "backend"]


@pytest.mark.django_db
def test_django_test_connection_uses_in_memory_sqlite_with_pragmas() -> None:
    """Django's test runner uses an in-memory SQLite DB with PRAGMAs, FK checks, and FTS5."""
    db_name = str(connection.settings_dict["NAME"])
    assert db_name == ":memory:" or "mode=memory" in db_name

    with connection.cursor() as cursor:
        cursor.execute("PRAGMA synchronous;")
        assert cursor.fetchone()[0] == 1  # NORMAL

        cursor.execute("PRAGMA foreign_keys;")
        assert cursor.fetchone()[0] == 1  # ON

        cursor.execute("PRAGMA busy_timeout;")
        assert cursor.fetchone()[0] == 5000

        cursor.execute("CREATE TEMP TABLE fk_parent (id INTEGER PRIMARY KEY);")
        cursor.execute(
            "CREATE TEMP TABLE fk_child ("
            "id INTEGER PRIMARY KEY, "
            "parent_id INTEGER NOT NULL REFERENCES fk_parent(id)"
            ");"
        )
        with pytest.raises(IntegrityError):
            cursor.execute("INSERT INTO fk_child (parent_id) VALUES (9999);")

        cursor.execute(
            "CREATE VIRTUAL TABLE temp_fts_check USING fts5(body, tokenize='porter unicode61');"
        )
        cursor.execute("INSERT INTO temp_fts_check(body) VALUES ('diving reefs in Monterey');")
        cursor.execute("SELECT body FROM temp_fts_check WHERE temp_fts_check MATCH 'dive';")
        assert cursor.fetchone()[0] == "diving reefs in Monterey"
        cursor.execute("DROP TABLE temp_fts_check;")


def test_in_memory_sqlite_fixture_supports_fts5_and_foreign_keys(
    in_memory_sqlite: sqlite3.Connection,
) -> None:
    """The shared in_memory_sqlite fixture provides an isolated DB with FTS5 and FK enforcement."""
    assert in_memory_sqlite.execute("PRAGMA foreign_keys;").fetchone()[0] == 1
    assert in_memory_sqlite.execute("PRAGMA busy_timeout;").fetchone()[0] == 5000

    in_memory_sqlite.execute("CREATE TABLE p (id INTEGER PRIMARY KEY);")
    in_memory_sqlite.execute("CREATE TABLE c (id INTEGER PRIMARY KEY, p_id INT REFERENCES p(id));")
    with pytest.raises(sqlite3.IntegrityError):
        in_memory_sqlite.execute("INSERT INTO c (p_id) VALUES (42);")


@pytest.mark.django_db
def test_file_backed_sqlite_connection_enforces_wal_and_pragmas(tmp_path: Path) -> None:
    """File-backed SQLite connections enforce WAL, synchronous=NORMAL, FK=ON, busy_timeout=5s."""
    test_db = tmp_path / "pragma_check.sqlite3"
    wrapper = DatabaseWrapper(
        {
            **settings.DATABASES["default"],
            "NAME": str(test_db),
        },
        alias="sqlite_pragma_test",
    )
    try:
        with wrapper.cursor() as cursor:
            cursor.execute("PRAGMA journal_mode;")
            journal_mode = cursor.fetchone()[0]

            cursor.execute("PRAGMA synchronous;")
            synchronous = cursor.fetchone()[0]

            cursor.execute("PRAGMA foreign_keys;")
            foreign_keys = cursor.fetchone()[0]

            cursor.execute("PRAGMA busy_timeout;")
            busy_timeout = cursor.fetchone()[0]

        assert journal_mode.lower() == "wal"
        assert synchronous == 1  # NORMAL
        assert foreign_keys == 1  # ON
        assert busy_timeout == 5000
    finally:
        wrapper.close()


@pytest.mark.django_db
def test_sqlite_immediate_transaction_waits_on_busy_timeout_across_threads(tmp_path: Path) -> None:
    """Overlapping BEGIN IMMEDIATE transactions serialize via busy_timeout without lock errors."""
    test_db = tmp_path / "immediate_lock.sqlite3"
    db_config = {**settings.DATABASES["default"], "NAME": str(test_db)}
    setup_wrapper = DatabaseWrapper(db_config, alias="immediate_setup")
    try:
        with setup_wrapper.cursor() as cursor:
            cursor.execute("CREATE TABLE counter (id INTEGER PRIMARY KEY, val INTEGER NOT NULL);")
            cursor.execute("INSERT INTO counter (id, val) VALUES (1, 0);")
    finally:
        setup_wrapper.close()

    writer1_acquired = threading.Event()
    errors: list[Exception] = []

    def writer_one() -> None:
        wrapper = DatabaseWrapper(db_config, alias="immediate_w1")
        try:
            wrapper.set_autocommit(False, force_begin_transaction_with_broken_autocommit=True)
            with wrapper.cursor() as cursor:
                cursor.execute("SELECT val FROM counter WHERE id = 1;")
                val = cursor.fetchone()[0]
                writer1_acquired.set()
                time.sleep(0.15)
                cursor.execute("UPDATE counter SET val = %s WHERE id = 1;", [val + 1])
            wrapper.commit()
        except Exception as exc:  # pragma: no cover
            errors.append(exc)
        finally:
            wrapper.close()

    def writer_two() -> None:
        assert writer1_acquired.wait(timeout=2.0)
        wrapper = DatabaseWrapper(db_config, alias="immediate_w2")
        try:
            wrapper.set_autocommit(False, force_begin_transaction_with_broken_autocommit=True)
            with wrapper.cursor() as cursor:
                cursor.execute("SELECT val FROM counter WHERE id = 1;")
                val = cursor.fetchone()[0]
                cursor.execute("UPDATE counter SET val = %s WHERE id = 1;", [val + 1])
            wrapper.commit()
        except Exception as exc:  # pragma: no cover
            errors.append(exc)
        finally:
            wrapper.close()

    t1 = threading.Thread(target=writer_one)
    t2 = threading.Thread(target=writer_two)
    t1.start()
    t2.start()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)

    assert not errors
    verify_wrapper = DatabaseWrapper(db_config, alias="immediate_verify")
    try:
        with verify_wrapper.cursor() as cursor:
            cursor.execute("SELECT val FROM counter WHERE id = 1;")
            assert cursor.fetchone()[0] == 2
    finally:
        verify_wrapper.close()


@pytest.mark.django_db
def test_whitenoise_serves_admin_static_assets_when_debug_false() -> None:
    """WhiteNoise serves Django Admin CSS with HTTP 200 even when DEBUG is False."""
    assert "whitenoise.middleware.WhiteNoiseMiddleware" in settings.MIDDLEWARE
    client = Client()
    with override_settings(DEBUG=False):
        response = client.get("/static/admin/css/base.css")
    assert response.status_code == 200
    assert "text/css" in response.headers["Content-Type"]


@pytest.mark.django_db
def test_ninja_health_openapi_docs_and_admin_routes() -> None:
    """Health is exempt from SSL redirect; OpenAPI/docs are 404 when DEBUG=False and 200 in dev."""
    assert callable(application)

    with override_settings(DEBUG=False, SECURE_SSL_REDIRECT=True):
        prod_client = Client()
        health_response = prod_client.get("/api/health")
        assert health_response.status_code == 200
        assert health_response.json() == {"status": "ok"}

        assert prod_client.get("/api/openapi.json", secure=True).status_code == 404
        assert prod_client.get("/api/docs", secure=True).status_code == 404
        assert prod_client.get("/admin/login/", secure=True).status_code == 200
        assert prod_client.get("/api/does-not-exist", secure=True).status_code == 404

    with override_settings(DEBUG=True, SECURE_SSL_REDIRECT=False):
        dev_client = Client()
        openapi_response = dev_client.get("/api/openapi.json")
        assert openapi_response.status_code == 200
        schema = openapi_response.json()
        assert schema["openapi"].startswith("3.1")
        assert "/api/health" in schema["paths"]

        docs_response = dev_client.get("/api/docs")
        assert docs_response.status_code == 200
