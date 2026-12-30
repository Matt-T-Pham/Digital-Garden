"""Shared pytest fixtures for in-memory SQLite unit testing."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

import pytest


@pytest.fixture
def in_memory_sqlite() -> Iterator[sqlite3.Connection]:
    """Yield an isolated temporary in-memory SQLite connection with project PRAGMAs applied."""
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    try:
        yield conn
    finally:
        conn.close()
