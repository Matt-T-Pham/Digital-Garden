"""Unit tests for the snapshot_db cold archival command and Litestream pipeline assets."""

from __future__ import annotations

import gzip
import os
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import RestrictedError
from django.test import override_settings
from django.utils import timezone

from content.models import Category, Post, PostMedia, PostTag, Tag


def _create_sample_wal_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL);")
        conn.execute("INSERT INTO notes (body) VALUES ('hello digital garden');")
        conn.commit()
    finally:
        conn.close()


def test_vacuum_into_from_in_memory_sqlite_fixture(
    in_memory_sqlite: sqlite3.Connection,
    tmp_path: Path,
) -> None:
    """SQLite VACUUM INTO exports a consistent snapshot directly from an in-memory database."""
    in_memory_sqlite.execute("CREATE TABLE logs (id INTEGER PRIMARY KEY, title TEXT NOT NULL);")
    in_memory_sqlite.execute("INSERT INTO logs (title) VALUES ('Morning BJJ roll');")
    in_memory_sqlite.commit()

    snapshot_file = tmp_path / "mem_snapshot.sqlite3"
    in_memory_sqlite.execute("VACUUM INTO ?", (str(snapshot_file),))

    restored = sqlite3.connect(str(snapshot_file))
    try:
        assert restored.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
        assert restored.execute("SELECT title FROM logs;").fetchall() == [("Morning BJJ roll",)]
    finally:
        restored.close()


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


def test_snapshot_db_fails_for_missing_database_file(tmp_path: Path) -> None:
    """snapshot_db raises CommandError when the target SQLite file does not exist."""
    missing_db = tmp_path / "missing.sqlite3"
    with pytest.raises(CommandError, match="Source SQLite database not found"):
        call_command("snapshot_db", db_path=str(missing_db), local_only=True)


def test_snapshot_db_rejects_in_memory_database() -> None:
    """snapshot_db explicitly rejects :memory: paths with a clear CommandError."""
    with pytest.raises(CommandError, match="in-memory SQLite database"):
        call_command("snapshot_db", db_path=":memory:", local_only=True)


def test_litestream_config_and_entrypoint_invariants() -> None:
    """Litestream config and entrypoint enforce /app/data replication and restore semantics."""
    litestream_yml = (settings.BASE_DIR / "litestream.yml").read_text(encoding="utf-8")
    assert "/app/data/db.sqlite3" in litestream_yml
    assert "region: auto" in litestream_yml
    assert "force-path-style: true" in litestream_yml

    entrypoint = settings.BASE_DIR / "entrypoint.sh"
    assert entrypoint.exists()
    assert os.access(entrypoint, os.X_OK)
    entrypoint_text = entrypoint.read_text(encoding="utf-8")
    assert "litestream restore -if-replica-exists" in entrypoint_text
    assert "litestream replicate" in entrypoint_text


@pytest.mark.django_db
def test_published_post_manager_isolates_drafts_null_and_future_posts() -> None:
    """Post.published.all() returns only non-draft posts with published_at <= now()."""
    category = Category.objects.create(slug="engineering", name="Engineering", icon_key="cpu")
    now = timezone.now()

    published_post = Post.objects.create(
        title="Published Note",
        slug="published-note",
        content_markdown="Live content.",
        category=category,
        published_at=now - timedelta(hours=1),
        published_local_date=date(2025, 6, 15),
        is_draft=False,
    )
    Post.objects.create(
        title="Draft Note",
        slug="draft-note",
        content_markdown="Hidden draft.",
        category=category,
        published_at=now - timedelta(hours=1),
        published_local_date=date(2025, 6, 15),
        is_draft=True,
    )
    Post.objects.create(
        title="Unscheduled Note",
        slug="unscheduled-note",
        content_markdown="Missing published_at.",
        category=category,
        published_at=None,
        published_local_date=None,
        is_draft=False,
    )
    Post.objects.create(
        title="Scheduled Future Note",
        slug="future-note",
        content_markdown="Scheduled for tomorrow.",
        category=category,
        published_at=now + timedelta(days=1),
        published_local_date=date(2026, 12, 31),
        is_draft=False,
    )

    assert Post.objects.count() == 4
    assert list(Post.published.all()) == [published_post]


@pytest.mark.django_db
def test_published_month_day_generated_column_and_index_usage() -> None:
    """published_month_day populates automatically and On This Day queries use its index."""
    category = Category.objects.create(slug="scuba", name="Scuba", icon_key="waves")
    now = timezone.now()

    post = Post.objects.create(
        title="Monterey Kelp Dive",
        slug="monterey-kelp-dive",
        content_markdown="Visibility 30ft at Point Lobos.",
        category=category,
        published_at=now - timedelta(days=1),
        published_local_date=date(2024, 7, 4),
        is_draft=False,
    )
    draft_without_date = Post.objects.create(
        title="Undated Draft",
        slug="undated-draft",
        content_markdown="Work in progress.",
        category=category,
        published_local_date=None,
        is_draft=True,
    )

    post.refresh_from_db()
    draft_without_date.refresh_from_db()
    assert post.published_month_day == "07-04"
    assert draft_without_date.published_month_day is None
    assert list(Post.published.on_this_day("07-04")) == [post]

    for expected_index, qs in (
        ("idx_post_on_this_day", Post.published.on_this_day("07-04")),
        ("idx_post_published_feed", Post.published.all()),
        ("idx_post_category", Post.published.filter(category=category)),
    ):
        sql, params = qs.query.sql_with_params()
        with connection.cursor() as cursor:
            cursor.execute(f"EXPLAIN QUERY PLAN {sql}", params)
            plan_lines = " ".join(str(row) for row in cursor.fetchall())
        assert expected_index in plan_lines


@pytest.mark.django_db
def test_post_auto_generates_plain_text_excerpt_and_preserves_explicit_excerpt() -> None:
    """Empty excerpts auto-generate stripped plain text; explicit excerpts stay intact."""
    category = Category.objects.create(slug="journal", name="Journal", icon_key="book")

    auto_post = Post.objects.create(
        title="Auto Excerpt",
        slug="auto-excerpt",
        content_markdown="# Heading\n\nLogged a [great dive](https://example.com) with `nitrox`.",
        category=category,
    )
    assert auto_post.excerpt == "Heading Logged a great dive with ."

    manual_post = Post.objects.create(
        title="Manual Excerpt",
        slug="manual-excerpt",
        excerpt="Custom curated summary.",
        content_markdown="# Ignored for excerpt",
        category=category,
    )
    assert manual_post.excerpt == "Custom curated summary."


@pytest.mark.django_db
def test_category_restrict_post_media_set_null_and_post_tag_cascade() -> None:
    """Referential rules enforce RESTRICT on Category, SET NULL on PostMedia, CASCADE on PostTag."""
    category = Category.objects.create(slug="outdoors", name="Outdoors", icon_key="tent")
    tag = Tag.objects.create(slug="car-camping-rav4", name="Car Camping RAV4")
    post = Post.objects.create(
        title="Eastern Sierra Camp",
        slug="eastern-sierra-camp",
        content_markdown="Cold night under clear stars.",
        category=category,
    )
    post.tags.add(tag)

    media = PostMedia.objects.create(
        post=post,
        r2_object_key="media/2026/sierra-camp.jpg",
        public_url="https://cdn.example.com/media/2026/sierra-camp.jpg",
        width=4000,
        height=3000,
        blurhash="LEHV6nWB2yk8pyo0adR*.7kCMdnj",
        alt_text="RAV4 parked beside pine trees at dusk",
        camera_metadata_json={"focal_length": "35mm", "aperture": "f/2.8", "iso": 400},
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        PostTag.objects.create(post=post, tag=tag)

    with pytest.raises(RestrictedError):
        category.delete()

    post.delete()

    assert PostTag.objects.count() == 0
    media.refresh_from_db()
    assert media.post is None
    assert media.camera_metadata_json == {"focal_length": "35mm", "aperture": "f/2.8", "iso": 400}

    category.delete()
    assert Category.objects.count() == 0


def _fts5_match_ids(query: str) -> list[int]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT rowid FROM Post_Search WHERE Post_Search MATCH %s ORDER BY rowid;",
            [query],
        )
        return [row[0] for row in cursor.fetchall()]


@pytest.mark.django_db
def test_fts5_indexes_published_posts_with_porter_stemming() -> None:
    """Published posts index into Post_Search with porter unicode61 stemming; drafts stay out."""
    category = Category.objects.create(slug="field-notes", name="Field Notes", icon_key="compass")
    now = timezone.now()

    published = Post.objects.create(
        title="Diving Cold Kelp Forests",
        slug="diving-cold-kelp-forests",
        excerpt="Sub-50F Monterey visibility notes.",
        content_markdown="Logging nitrogen loading and drysuit trim.",
        category=category,
        published_at=now - timedelta(hours=1),
        published_local_date=date(2025, 10, 12),
        is_draft=False,
    )
    Post.objects.create(
        title="Secret Draft Diving Notes",
        slug="secret-draft-diving-notes",
        excerpt="Unpublished draft.",
        content_markdown="Should never appear in Post_Search while is_draft=1.",
        category=category,
        published_at=now - timedelta(hours=1),
        published_local_date=date(2025, 10, 12),
        is_draft=True,
    )

    # Porter stemming matches "diving" via "dive" and "logging" via "log"
    assert _fts5_match_ids("dive") == [published.id]
    assert _fts5_match_ids("log") == [published.id]
    assert _fts5_match_ids("visibility") == [published.id]
    assert _fts5_match_ids("Secret") == []


@pytest.mark.django_db
def test_fts5_triggers_sync_draft_publish_edit_unpublish_and_delete() -> None:
    """Guarded INSERT/UPDATE/DELETE triggers stay consistent across draft/publish transitions."""
    category = Category.objects.create(slug="training", name="Training", icon_key="dumbbell")
    now = timezone.now()

    # 1. Draft insert -> draft edit -> draft delete must not corrupt FTS5
    ephemeral_draft = Post.objects.create(
        title="Ephemeral Draft",
        slug="ephemeral-draft",
        content_markdown="Initial draft body.",
        category=category,
        is_draft=True,
    )
    ephemeral_draft.title = "Edited Ephemeral Draft"
    ephemeral_draft.save()
    ephemeral_draft.delete()
    assert _fts5_match_ids("Ephemeral") == []

    # 2. Draft -> publish -> edit -> unpublish -> republish -> delete
    post = Post.objects.create(
        title="BJJ Guard Retention",
        slug="bjj-guard-retention",
        content_markdown="Framing and hip escapes during sparring.",
        category=category,
        published_at=now - timedelta(minutes=10),
        published_local_date=date(2025, 11, 2),
        is_draft=True,
    )
    assert _fts5_match_ids("sparring") == []

    post.is_draft = False
    post.save()
    assert _fts5_match_ids("spar") == [post.id]

    post.content_markdown = "Half-guard underhook sweeps and knee-cut passing."
    post.excerpt = ""
    post.save()
    assert _fts5_match_ids("spar") == []
    assert _fts5_match_ids("sweep") == [post.id]

    post.is_draft = True
    post.save()
    assert _fts5_match_ids("sweep") == []

    post.is_draft = False
    post.save()
    assert _fts5_match_ids("sweep") == [post.id]

    post.delete()
    assert _fts5_match_ids("sweep") == []

