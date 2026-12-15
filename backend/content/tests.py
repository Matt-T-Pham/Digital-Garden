"""Tests for the snapshot_db cold archival management command."""

from __future__ import annotations

import gzip
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings


def _create_sample_wal_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL);")
        conn.execute("INSERT INTO notes (body) VALUES ('hello digital garden');")
        conn.commit()
    finally:
        conn.close()


def test_snapshot_db_local_only_creates_valid_gzipped_sqlite_archive(tmp_path: Path) -> None:
    """VACUUM INTO produces a valid, compressed SQLite database containing all committed rows."""
    source_db = tmp_path / "db.sqlite3"
    out_dir = tmp_path / "archives"
    _create_sample_wal_db(source_db)

    archive_path_str = call_command(
        "snapshot_db",
        db_path=str(source_db),
        local_only=True,
        output_dir=str(out_dir),
    )

    archive_path = Path(archive_path_str)
    assert archive_path.exists()
    assert archive_path.parent == out_dir
    assert archive_path.name.startswith("db-")
    assert archive_path.name.endswith(".sqlite3.gz")

    restored_db = tmp_path / "restored.sqlite3"
    with gzip.open(archive_path, "rb") as src, restored_db.open("wb") as dst:
        dst.write(src.read())

    conn = sqlite3.connect(str(restored_db))
    try:
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
        rows = conn.execute("SELECT body FROM notes;").fetchall()
        assert rows == [("hello digital garden",)]
    finally:
        conn.close()


@override_settings(
    R2_BUCKET_NAME="garden-backups",
    R2_ENDPOINT_URL="https://acct123.r2.cloudflarestorage.com",
    R2_ACCESS_KEY_ID="test-access-key",
    R2_SECRET_ACCESS_KEY="test-secret-key",
)
def test_snapshot_db_uploads_compressed_archive_to_r2(tmp_path: Path) -> None:
    """snapshot_db uploads a gzip archive to the configured R2 bucket and cleans up temp files."""
    source_db = tmp_path / "db.sqlite3"
    _create_sample_wal_db(source_db)

    uploaded: dict[str, object] = {}

    def fake_upload_file(filename: str, bucket: str, key: str, ExtraArgs: dict[str, str]) -> None:
        uploaded["exists_during_upload"] = Path(filename).exists()
        uploaded["size"] = Path(filename).stat().st_size
        uploaded["bucket"] = bucket
        uploaded["key"] = key
        uploaded["extra_args"] = ExtraArgs
        uploaded["temp_path"] = Path(filename)

    mock_client = MagicMock()
    mock_client.upload_file.side_effect = fake_upload_file

    with patch("content.management.commands.snapshot_db.boto3.client", return_value=mock_client):
        object_key = call_command(
            "snapshot_db",
            db_path=str(source_db),
            prefix="snapshots/cold",
        )

    assert uploaded["exists_during_upload"] is True
    assert isinstance(uploaded["size"], int) and uploaded["size"] > 0
    assert uploaded["bucket"] == "garden-backups"
    assert uploaded["key"] == object_key
    assert object_key.startswith("snapshots/cold/db-")
    assert object_key.endswith(".sqlite3.gz")
    assert uploaded["extra_args"] == {"ContentType": "application/gzip"}
    assert not Path(str(uploaded["temp_path"])).exists()


@override_settings(
    R2_BUCKET_NAME="",
    R2_ENDPOINT_URL="",
    R2_ACCESS_KEY_ID="",
    R2_SECRET_ACCESS_KEY="",
)
def test_snapshot_db_fails_without_r2_credentials_when_not_local_only(tmp_path: Path) -> None:
    """snapshot_db raises CommandError if R2 credentials are missing for remote archival."""
    source_db = tmp_path / "db.sqlite3"
    _create_sample_wal_db(source_db)

    with pytest.raises(CommandError, match="Missing required Cloudflare R2 configuration"):
        call_command("snapshot_db", db_path=str(source_db))
