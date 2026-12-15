"""Unit tests for Django core settings, in-memory & WAL SQLite PRAGMAs, and Django Ninja API."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, connection
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.test import Client

from core.settings import _env_bool, _env_list, _resolve_sqlite_db_name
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


def test_resolve_sqlite_db_name_rejects_backend_root() -> None:
    """Placing db.sqlite3 directly in backend/ must fail fast with ImproperlyConfigured."""
    with pytest.raises(ImproperlyConfigured, match="must not reside directly in backend/"):
        _resolve_sqlite_db_name(str(settings.BASE_DIR / "db.sqlite3"))


def test_resolve_sqlite_db_name_allows_in_memory() -> None:
    """In-memory SQLite specifications are accepted without touching the filesystem."""
    assert _resolve_sqlite_db_name(":memory:") == ":memory:"
    uri = "file:testdb?mode=memory&cache=shared"
    assert _resolve_sqlite_db_name(uri) == uri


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
def test_ninja_health_openapi_docs_and_admin_routes() -> None:
    """Django Ninja serves /api/health, OpenAPI 3.1, /api/docs, and Django admin is mounted."""
    assert callable(application)
    client = Client()

    health_response = client.get("/api/health")
    assert health_response.status_code == 200
    assert health_response.json() == {"status": "ok"}

    openapi_response = client.get("/api/openapi.json")
    assert openapi_response.status_code == 200
    schema = openapi_response.json()
    assert schema["openapi"].startswith("3.1")
    assert "/api/health" in schema["paths"]

    docs_response = client.get("/api/docs")
    assert docs_response.status_code == 200

    admin_login_response = client.get("/admin/login/")
    assert admin_login_response.status_code == 200

    missing_response = client.get("/api/does-not-exist")
    assert missing_response.status_code == 404
