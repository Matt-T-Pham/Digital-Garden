"""Tests for Django core settings, SQLite WAL PRAGMAs, and Django Ninja API."""

from __future__ import annotations

from pathlib import Path

import pytest
from django.conf import settings
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.test import Client


def test_sqlite_database_isolated_in_data_directory() -> None:
    """Configured SQLite database path must reside inside backend/data/ rather than backend/."""
    db_path = Path(settings.SQLITE_DB_PATH).resolve()
    assert db_path.parent == (settings.BASE_DIR / "data").resolve()
    assert db_path.name == "db.sqlite3"
    assert db_path.parent != settings.BASE_DIR.resolve()


@pytest.mark.django_db
def test_sqlite_connection_enforces_wal_and_pragmas(tmp_path: Path) -> None:
    """New SQLite connections enforce WAL, synchronous=NORMAL, foreign_keys=ON, busy_timeout=5s."""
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


def test_ninja_health_and_openapi_schema() -> None:
    """Django Ninja serves /api/health and an OpenAPI 3.1 schema at /api/openapi.json."""
    client = Client()

    health_response = client.get("/api/health")
    assert health_response.status_code == 200
    assert health_response.json() == {"status": "ok"}

    openapi_response = client.get("/api/openapi.json")
    assert openapi_response.status_code == 200
    schema = openapi_response.json()
    assert schema["openapi"].startswith("3.1")
    assert "/api/health" in schema["paths"]
