"""Unit tests for content models, constraints, FTS5 search, snapshot_db, and Litestream assets."""

from __future__ import annotations

import gzip
import os
import sqlite3
import subprocess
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

from content.managers import sanitize_fts5_query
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
    """Litestream config and entrypoint enforce v0.5 R2 replication and restore semantics."""
    litestream_yml = (settings.BASE_DIR / "litestream.yml").read_text(encoding="utf-8")
    assert "snapshot:" in litestream_yml
    assert "retention: 168h" in litestream_yml
    assert "\n  - path: ${SQLITE_DB_PATH:-/app/data/db.sqlite3}" in litestream_yml
    assert "\n    replica:\n" in litestream_yml
    assert "replicas:" not in litestream_yml
    assert "region: auto" in litestream_yml
    assert "force-path-style: true" in litestream_yml

    entrypoint = settings.BASE_DIR / "entrypoint.sh"
    assert entrypoint.exists()
    assert os.access(entrypoint, os.X_OK)
    entrypoint_text = entrypoint.read_text(encoding="utf-8")
    assert "litestream restore -if-replica-exists" in entrypoint_text
    assert "litestream replicate" in entrypoint_text
    assert "uv run" not in entrypoint_text


def test_entrypoint_fails_fast_when_litestream_credentials_missing(tmp_path: Path) -> None:
    """entrypoint.sh exits non-zero when LITESTREAM_DISABLE is false and R2 vars are absent."""
    entrypoint = settings.BASE_DIR / "entrypoint.sh"
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "SQLITE_DB_PATH": str(tmp_path / "data" / "db.sqlite3"),
        "LITESTREAM_DISABLE": "false",
    }
    result = subprocess.run(
        ["bash", str(entrypoint)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "Litestream R2 credentials are required" in result.stderr


@pytest.mark.django_db
def test_published_post_manager_isolates_drafts_and_enforces_published_date_constraints() -> None:
    """Post.published isolates drafts/future posts; DB constraint rejects undated published rows."""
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
        title="Scheduled Future Note",
        slug="future-note",
        content_markdown="Scheduled for tomorrow.",
        category=category,
        published_at=now + timedelta(days=1),
        published_local_date=date(2026, 12, 31),
        is_draft=False,
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        Post.objects.create(
            title="Unscheduled Published Note",
            slug="unscheduled-note",
            content_markdown="Missing published_at.",
            category=category,
            published_at=None,
            published_local_date=date(2025, 6, 15),
            is_draft=False,
        )

    with pytest.raises(IntegrityError), transaction.atomic():
        Post.objects.create(
            title="Missing Local Date Published Note",
            slug="missing-local-date-note",
            content_markdown="Missing published_local_date.",
            category=category,
            published_at=now - timedelta(hours=1),
            published_local_date=None,
            is_draft=False,
        )

    assert Post.objects.count() == 3
    assert list(Post.published.all()) == [published_post]


@pytest.mark.django_db
def test_post_media_rejects_zero_or_negative_dimensions() -> None:
    """PostMedia DB constraint enforces strictly positive width and height for Zero-CLS ratios."""
    with pytest.raises(IntegrityError), transaction.atomic():
        PostMedia.objects.create(
            r2_object_key="media/bad-width.jpg",
            public_url="https://cdn.example.com/media/bad-width.jpg",
            width=0,
            height=800,
            blurhash="LEHV6nWB2yk8pyo0adR*.7kCMdnj",
        )

    with pytest.raises(IntegrityError), transaction.atomic():
        PostMedia.objects.create(
            r2_object_key="media/bad-height.jpg",
            public_url="https://cdn.example.com/media/bad-height.jpg",
            width=1200,
            height=-10,
            blurhash="LEHV6nWB2yk8pyo0adR*.7kCMdnj",
        )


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
    """Auto excerpts preserve inline code/hyphens/colons and refresh on edit; custom ones stick."""
    category = Category.objects.create(slug="journal", name="Journal", icon_key="book")

    auto_post = Post.objects.create(
        title="Auto Excerpt",
        slug="auto-excerpt",
        content_markdown=(
            "# Heading\n\n"
            "Logged a [great dive](https://example.com) with `nitrox` at 10:30 "
            "using **Cozy-Tech** gear.\n\n"
            ":::gear-loadout\n"
            "- Drysuit\n"
            ":::\n\n"
            "```python\nprint('hidden code block')\n```"
        ),
        category=category,
    )
    assert auto_post.excerpt == (
        "Heading Logged a great dive with nitrox at 10:30 using Cozy-Tech gear. Drysuit"
    )

    auto_post.content_markdown = "Updated `car-camping-rav4` field report."
    auto_post.save()
    assert auto_post.excerpt == "Updated car-camping-rav4 field report."

    manual_post = Post.objects.create(
        title="Manual Excerpt",
        slug="manual-excerpt",
        excerpt="Custom curated summary.",
        content_markdown="# Ignored for excerpt",
        category=category,
    )
    manual_post.content_markdown = "Edited body should not overwrite curated summary."
    manual_post.save()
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

    assert _fts5_match_ids("dive") == [published.id]
    assert _fts5_match_ids("log") == [published.id]
    assert _fts5_match_ids("visibility") == [published.id]
    assert _fts5_match_ids("Secret") == []


@pytest.mark.django_db
def test_fts5_triggers_sync_draft_publish_edit_unpublish_and_delete() -> None:
    """Guarded INSERT/UPDATE/DELETE triggers stay consistent across draft/publish transitions."""
    category = Category.objects.create(slug="training", name="Training", icon_key="dumbbell")
    now = timezone.now()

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


@pytest.mark.django_db
def test_published_search_sanitizes_fts5_operators_and_blocks_future_posts() -> None:
    """Post.published.search() safely handles FTS5 punctuation/operators and hides future posts."""
    assert sanitize_fts5_query('   --- ??? ""  ') == ""
    assert sanitize_fts5_query('car-camping-rav4 "unclosed') == '"car-camping-rav4" "unclosed"'

    category = Category.objects.create(slug="expeditions", name="Expeditions", icon_key="mountain")
    now = timezone.now()

    camp_post = Post.objects.create(
        title="car-camping-rav4 Sierra Trip",
        slug="rav4-sierra-trip",
        content_markdown="Departed at 10:30 for BJJ sparring and alpine camping.",
        category=category,
        published_at=now - timedelta(days=2),
        published_local_date=date(2025, 9, 10),
        is_draft=False,
    )
    Post.objects.create(
        title="Future Embargoed car-camping-rav4",
        slug="future-rav4-post",
        content_markdown="Scheduled for next week with embargoedtoken.",
        category=category,
        published_at=now + timedelta(days=7),
        published_local_date=date(2027, 1, 1),
        is_draft=False,
    )
    Post.objects.create(
        title="Draft car-camping-rav4",
        slug="draft-rav4-post",
        content_markdown="Secret drafttoken.",
        category=category,
        is_draft=True,
    )

    assert list(Post.published.search("car-camping-rav4")) == [camp_post]
    assert list(Post.published.search('spar "alpine')) == [camp_post]
    assert list(Post.published.search('spar "unclosed')) == []
    assert list(Post.published.search("AND OR NOT * title:secret")) == []
    assert list(Post.published.search("   --- ???  ")) == []
    assert list(Post.published.search("embargoedtoken")) == []
    assert list(Post.published.search("drafttoken")) == []


@pytest.mark.django_db
def test_api_posts_cursor_pagination_tie_breaking_and_filters(
    django_assert_num_queries: object,
) -> None:
    """GET /api/posts/ enforces Post.published, keyset pagination, and category/tag filtering."""
    from django.test import Client

    eng = Category.objects.create(slug="engineering", name="Engineering", icon_key="cpu")
    scuba = Category.objects.create(slug="scuba", name="Scuba", icon_key="waves")
    arch_tag = Tag.objects.create(slug="software-architecture", name="Software Architecture")
    camp_tag = Tag.objects.create(slug="car-camping-rav4", name="Car Camping RAV4")

    now = timezone.now()
    tied_ts = now - timedelta(hours=2)

    p1 = Post.objects.create(
        title="Oldest Published",
        slug="oldest-published",
        content_markdown="Oldest note.",
        category=scuba,
        published_at=now - timedelta(days=2),
        published_local_date=date(2025, 1, 10),
        is_draft=False,
    )
    p2 = Post.objects.create(
        title="Tied Older ID",
        slug="tied-older-id",
        content_markdown="Second note with tied timestamp.",
        category=eng,
        published_at=tied_ts,
        published_local_date=date(2025, 3, 15),
        is_draft=False,
    )
    p3 = Post.objects.create(
        title="Tied Newer ID",
        slug="tied-newer-id",
        content_markdown="Third note with tied timestamp.",
        category=eng,
        published_at=tied_ts,
        published_local_date=date(2025, 3, 15),
        is_draft=False,
    )
    p2.tags.add(arch_tag)
    p3.tags.add(arch_tag, camp_tag)

    # Draft & future-scheduled posts must never appear in the public feed
    Post.objects.create(
        title="Hidden Draft",
        slug="hidden-draft",
        content_markdown="Draft content.",
        category=eng,
        is_draft=True,
    )
    Post.objects.create(
        title="Hidden Future",
        slug="hidden-future",
        content_markdown="Future content.",
        category=eng,
        published_at=now + timedelta(days=5),
        published_local_date=date(2027, 1, 5),
        is_draft=False,
    )

    client = Client()

    # Page 1 (limit=2) -> [p3, p2] in constant query count (2 queries: posts+category, tags)
    with django_assert_num_queries(2):  # type: ignore[operator]
        page1_res = client.get("/api/posts/?limit=2")
    assert page1_res.status_code == 200
    page1 = page1_res.json()
    assert [item["slug"] for item in page1["items"]] == [p3.slug, p2.slug]
    assert page1["has_more"] is True
    assert isinstance(page1["next_cursor"], str)

    # Page 2 using opaque cursor -> [p1] and has_more=False
    page2_res = client.get(f"/api/posts/?limit=2&cursor={page1['next_cursor']}")
    assert page2_res.status_code == 200
    page2 = page2_res.json()
    assert [item["slug"] for item in page2["items"]] == [p1.slug]
    assert page2["has_more"] is False
    assert page2["next_cursor"] is None

    # Category and tag filters
    cat_res = client.get("/api/posts/?category=scuba")
    assert cat_res.status_code == 200
    assert [item["slug"] for item in cat_res.json()["items"]] == [p1.slug]

    tag_res = client.get("/api/posts/?category=engineering&tag=car-camping-rav4")
    assert tag_res.status_code == 200
    assert [item["slug"] for item in tag_res.json()["items"]] == [p3.slug]

    # Malformed cursor returns HTTP 400
    assert client.get("/api/posts/?cursor=not-valid-base64!!!").status_code == 400


@pytest.mark.django_db
def test_api_post_detail_taxonomy_on_this_day_and_search() -> None:
    """Public detail, taxonomy, on-this-day, and search endpoints honor draft/date isolation."""
    from django.test import Client

    cat = Category.objects.create(slug="expeditions", name="Expeditions", icon_key="compass")
    tag = Tag.objects.create(slug="car-camping-rav4", name="Car Camping RAV4")
    now = timezone.now()

    post = Post.objects.create(
        title="Leap Day Expedition",
        slug="leap-day-expedition",
        content_markdown="# Camp\n\nPacked `car-camping-rav4` sleeping pad for diving.",
        cover_image_url="https://cdn.example.com/cover.jpg",
        cover_blurhash="LEHV6nWB2yk8pyo0adR*.7kCMdnj",
        category=cat,
        published_at=now - timedelta(days=1),
        published_local_date=date(2024, 2, 29),
        is_draft=False,
    )
    post.tags.add(tag)
    PostMedia.objects.create(
        post=post,
        r2_object_key="media/2024/camp.jpg",
        public_url="https://cdn.example.com/media/2024/camp.jpg",
        width=2400,
        height=1600,
        blurhash="LEHV6nWB2yk8pyo0adR*.7kCMdnj",
        alt_text="Alpine bivouac",
        camera_metadata_json={"iso": 200},
    )
    draft = Post.objects.create(
        title="Secret Leap Draft",
        slug="secret-leap-draft",
        content_markdown="Diving draft should return 404.",
        category=cat,
        published_local_date=date(2024, 2, 29),
        is_draft=True,
    )

    client = Client()

    # Post detail returns Markdown + media_items for published post; 404 for drafts
    detail_res = client.get(f"/api/posts/{post.slug}/")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["slug"] == post.slug
    assert detail["content_markdown"] == post.content_markdown
    assert detail["published_month_day"] == "02-29"
    assert len(detail["media_items"]) == 1
    assert detail["media_items"][0]["width"] == 2400
    assert client.get(f"/api/posts/{draft.slug}/").status_code == 404

    # Taxonomy endpoint
    tax_res = client.get("/api/taxonomy/")
    assert tax_res.status_code == 200
    assert tax_res.json()["categories"][0]["slug"] == "expeditions"
    assert tax_res.json()["tags"][0]["slug"] == "car-camping-rav4"

    # On This Day supports leap day (02-29) and rejects impossible calendar dates (02-30)
    otd_res = client.get("/api/on-this-day/?month_day=02-29")
    assert otd_res.status_code == 200
    assert otd_res.json()["month_day"] == "02-29"
    assert [item["slug"] for item in otd_res.json()["items"]] == [post.slug]
    assert client.get("/api/on-this-day/?month_day=02-30").status_code == 400
    assert client.get("/api/on-this-day/?month_day=2-9").status_code == 400

    # FTS5 Search endpoint handles Porter stemming, hyphens, and never leaks drafts
    search_res = client.get("/api/search/?q=dive&category=expeditions&tag=car-camping-rav4")
    assert search_res.status_code == 200
    assert [item["slug"] for item in search_res.json()["items"]] == [post.slug]

    hyphen_res = client.get("/api/search/?q=car-camping-rav4")
    assert hyphen_res.status_code == 200
    assert [item["slug"] for item in hyphen_res.json()["items"]] == [post.slug]

    assert client.get("/api/search/?q=Secret").json()["items"] == []
    assert client.get("/api/search/?q=").status_code == 422


@pytest.mark.django_db
def test_openapi_3_1_schema_exposes_all_public_read_endpoints_in_debug_mode() -> None:
    """OpenAPI 3.1 export exposes every public read endpoint and schema for openapi-typescript."""
    from django.test import Client

    with override_settings(DEBUG=True, SECURE_SSL_REDIRECT=False):
        client = Client()
        res = client.get("/api/openapi.json")
    assert res.status_code == 200
    schema = res.json()
    assert schema["openapi"].startswith("3.1")
    for path in (
        "/api/health",
        "/api/posts/",
        "/api/posts/{slug}/",
        "/api/taxonomy/",
        "/api/on-this-day/",
        "/api/search/",
        "/api/media/presign/",
        "/api/media/",
    ):
        assert path in schema["paths"]

    component_schemas = schema["components"]["schemas"]
    for schema_name in (
        "PostFeedPageOut",
        "PostDetailOut",
        "PostSummaryOut",
        "PostMediaOut",
        "PresignMediaIn",
        "PresignMediaOut",
        "PostMediaCreateIn",
        "CameraMetadataIn",
        "OnThisDayResponseOut",
        "SearchResponseOut",
        "TaxonomyOut",
    ):
        assert schema_name in component_schemas


@pytest.mark.django_db
def test_api_media_presign_enforces_auth_csrf_mime_size_and_60s_s3v4_signature() -> None:
    """POST /api/media/presign/ enforces Access+Staff+CSRF, MIME allowlist, ceiling & 60s S3v4."""
    from urllib.parse import parse_qs, urlparse

    from django.contrib.auth import get_user_model
    from django.test import Client

    user_model = get_user_model()
    staff_user = user_model.objects.create_user(
        username="creator",
        email="creator@example.com",
        password="test-password-123!",
        is_staff=True,
    )
    regular_user = user_model.objects.create_user(
        username="reader",
        email="reader@example.com",
        password="test-password-123!",
        is_staff=False,
    )

    r2_settings = {
        "DEBUG": True,
        "CF_ACCESS_BYPASS_LOCAL": True,
        "SECURE_SSL_REDIRECT": False,
        "R2_BUCKET_NAME": "digital-garden-media",
        "R2_ENDPOINT_URL": "https://acct123.r2.cloudflarestorage.com",
        "R2_ACCESS_KEY_ID": "test-access-key",
        "R2_SECRET_ACCESS_KEY": "test-secret-key",
        "R2_PUBLIC_BASE_URL": "https://media.example.com",
        "R2_MAX_UPLOAD_BYTES": 1024 * 1024,
    }

    # 1. Missing Cloudflare Access JWT is blocked by middleware (403) before Django Ninja.
    with override_settings(
        **{
            **r2_settings,
            "DEBUG": False,
            "CF_ACCESS_BYPASS_LOCAL": False,
            "CF_ACCESS_TEAM_DOMAIN": "https://team.cloudflareaccess.com",
            "CF_ACCESS_AUD": "aud-tag-123",
        }
    ):
        anon = Client()
        blocked = anon.post(
            "/api/media/presign/",
            data={"filename": "dive.webp", "content_type": "image/webp", "content_length": 1024},
            content_type="application/json",
        )
        assert blocked.status_code == 403

    # 2. Unauthenticated or non-staff session under valid Access context gets 401.
    with override_settings(**r2_settings):
        anon = Client()
        unauth = anon.post(
            "/api/media/presign/",
            data={"filename": "dive.webp", "content_type": "image/webp", "content_length": 1024},
            content_type="application/json",
        )
        assert unauth.status_code == 401

        non_staff_client = Client()
        non_staff_client.force_login(regular_user)
        forbidden = non_staff_client.post(
            "/api/media/presign/",
            data={"filename": "dive.webp", "content_type": "image/webp", "content_length": 1024},
            content_type="application/json",
        )
        assert forbidden.status_code == 401

        # 3. CSRF enforcement blocks staff POST without X-CSRFToken.
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(staff_user)
        missing_csrf = csrf_client.post(
            "/api/media/presign/",
            data={"filename": "dive.webp", "content_type": "image/webp", "content_length": 1024},
            content_type="application/json",
        )
        assert missing_csrf.status_code == 403

        # 4. Authenticated staff request issues a real S3v4 60s PUT URL signing MIME + length.
        staff_client = Client()
        staff_client.force_login(staff_user)
        ok_res = staff_client.post(
            "/api/media/presign/",
            data={
                "filename": "../../Monterey Reef Dive!.JPG",
                "content_type": "image/webp",
                "content_length": 54321,
            },
            content_type="application/json",
        )
        assert ok_res.status_code == 200
        body = ok_res.json()
        assert body["expires_in"] == 60
        assert body["required_headers"] == {"Content-Type": "image/webp"}
        assert body["r2_object_key"].startswith("media/")
        assert body["r2_object_key"].endswith("-monterey-reef-dive.webp")
        assert ".." not in body["r2_object_key"]
        assert body["public_url"] == f"https://media.example.com/{body['r2_object_key']}"

        parsed = urlparse(body["upload_url"])
        query = parse_qs(parsed.query)
        assert parsed.scheme == "https"
        assert parsed.netloc == "acct123.r2.cloudflarestorage.com"
        assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
        assert query["X-Amz-Expires"] == ["60"]
        signed_headers = set(query["X-Amz-SignedHeaders"][0].split(";"))
        assert {"host", "content-type", "content-length"}.issubset(signed_headers)

        # 5. Disallowed MIME type and oversized payloads are rejected.
        bad_mime = staff_client.post(
            "/api/media/presign/",
            data={
                "filename": "xss.svg",
                "content_type": "image/svg+xml",
                "content_length": 512,
            },
            content_type="application/json",
        )
        assert bad_mime.status_code == 422

        too_large = staff_client.post(
            "/api/media/presign/",
            data={
                "filename": "huge.jpg",
                "content_type": "image/jpeg",
                "content_length": 2 * 1024 * 1024,
            },
            content_type="application/json",
        )
        assert too_large.status_code == 400

    # 6. Missing R2 credentials fail closed with 503.
    with override_settings(**{**r2_settings, "R2_BUCKET_NAME": ""}):
        staff_client = Client()
        staff_client.force_login(staff_user)
        unconfigured = staff_client.post(
            "/api/media/presign/",
            data={"filename": "dive.webp", "content_type": "image/webp", "content_length": 1024},
            content_type="application/json",
        )
        assert unconfigured.status_code == 503


@pytest.mark.django_db
def test_api_media_registration_validates_allowlist_and_prevents_sensitive_exif_fields() -> None:
    """POST /api/media/ persists Zero-CLS metadata and rejects GPS/serial EXIF keys."""
    from django.contrib.auth import get_user_model
    from django.test import Client

    user_model = get_user_model()
    staff_user = user_model.objects.create_user(
        username="editor",
        password="test-password-123!",
        is_staff=True,
    )
    category = Category.objects.create(slug="photography", name="Photography", icon_key="camera")
    post = Post.objects.create(
        title="Kelp Forest Macro",
        slug="kelp-forest-macro",
        content_markdown="Macro test post.",
        category=category,
        is_draft=True,
    )
    valid_key = "media/2026/12/0123456789abcdef0123456789abcdef-kelp-forest.webp"

    with override_settings(
        DEBUG=True,
        CF_ACCESS_BYPASS_LOCAL=True,
        SECURE_SSL_REDIRECT=False,
        R2_PUBLIC_BASE_URL="https://media.example.com/",
    ):
        client = Client()
        client.force_login(staff_user)

        # Sensitive EXIF keys (GPS, serial number) are strictly forbidden by CameraMetadataIn.
        rejected_exif = client.post(
            "/api/media/",
            data={
                "post_id": post.id,
                "r2_object_key": valid_key,
                "width": 1920,
                "height": 1280,
                "blurhash": "LEHV6nWB2yk8pyo0adR*.7kCMdnj",
                "camera_metadata_json": {
                    "make": "Fujifilm",
                    "gps_latitude": 36.6002,
                    "serial_number": "SN-99999",
                },
            },
            content_type="application/json",
        )
        assert rejected_exif.status_code == 422

        # Path traversal / invalid prefix keys are rejected.
        bad_key = client.post(
            "/api/media/",
            data={
                "r2_object_key": "snapshots/cold/db.sqlite3.gz",
                "width": 1920,
                "height": 1280,
                "blurhash": "LEHV6nWB2yk8pyo0adR*.7kCMdnj",
            },
            content_type="application/json",
        )
        assert bad_key.status_code == 400

        # Valid registration persists allowlisted exposure metadata and derives public_url.
        created = client.post(
            "/api/media/",
            data={
                "post_id": post.id,
                "r2_object_key": valid_key,
                "width": 1920,
                "height": 1280,
                "blurhash": "LEHV6nWB2yk8pyo0adR*.7kCMdnj",
                "alt_text": "Kelp canopy at dusk",
                "camera_metadata_json": {
                    "make": "Fujifilm",
                    "model": "X-T5",
                    "lens_model": "XF35mmF1.4 R",
                    "focal_length_mm": 35.0,
                    "aperture_f": 2.0,
                    "shutter_speed": "1/500",
                    "iso": 200,
                },
            },
            content_type="application/json",
        )
        assert created.status_code == 201
        payload = created.json()
        assert payload["public_url"] == f"https://media.example.com/{valid_key}"
        assert payload["camera_metadata_json"] == {
            "make": "Fujifilm",
            "model": "X-T5",
            "lens_model": "XF35mmF1.4 R",
            "focal_length_mm": 35.0,
            "aperture_f": 2.0,
            "shutter_speed": "1/500",
            "iso": 200,
        }

        # Duplicate r2_object_key returns 409 Conflict.
        duplicate = client.post(
            "/api/media/",
            data={
                "r2_object_key": valid_key,
                "width": 1920,
                "height": 1280,
                "blurhash": "LEHV6nWB2yk8pyo0adR*.7kCMdnj",
            },
            content_type="application/json",
        )
        assert duplicate.status_code == 409

        # Unknown post_id returns 404.
        missing_post = client.post(
            "/api/media/",
            data={
                "post_id": 999999,
                "r2_object_key": "media/2026/12/abcdef0123456789abcdef0123456789-reef.webp",
                "width": 1920,
                "height": 1280,
                "blurhash": "LEHV6nWB2yk8pyo0adR*.7kCMdnj",
            },
            content_type="application/json",
        )
        assert missing_post.status_code == 404


@pytest.mark.django_db
def test_admin_post_editor_renders_r2_dropzone_and_auto_links_uploaded_media() -> None:
    """Django Admin Post form renders r2_uploader.js dropzone and links referenced PostMedia."""
    from django.contrib.admin.sites import AdminSite
    from django.contrib.auth import get_user_model
    from django.test import Client, RequestFactory

    from content.admin import PostAdmin

    user_model = get_user_model()
    superuser = user_model.objects.create_superuser(
        username="admin",
        email="admin@example.com",
        password="admin-password-123!",
    )
    category = Category.objects.create(slug="scuba", name="Scuba", icon_key="waves")
    post = Post.objects.create(
        title="Point Lobos Dive",
        slug="point-lobos-dive",
        content_markdown="Initial log.",
        category=category,
        is_draft=True,
    )

    with override_settings(
        DEBUG=True,
        CF_ACCESS_BYPASS_LOCAL=True,
        SECURE_SSL_REDIRECT=False,
    ):
        client = Client()
        client.force_login(superuser)

        add_res = client.get("/admin/content/post/add/")
        assert add_res.status_code == 200
        add_html = add_res.content.decode("utf-8")
        assert "data-r2-dropzone" in add_html
        assert 'data-presign-url="/api/media/presign/"' in add_html
        assert 'data-register-url="/api/media/"' in add_html
        assert "content/js/r2_uploader.js" in add_html

        change_res = client.get(f"/admin/content/post/{post.id}/change/")
        assert change_res.status_code == 200
        change_html = change_res.content.decode("utf-8")
        assert f'data-post-id="{post.id}"' in change_html

    # Unattached PostMedia uploaded while drafting is auto-linked on PostAdmin.save_model.
    media_url = (
        "https://media.example.com/media/2026/12/fedcba9876543210fedcba9876543210-lobos.webp"
    )
    unlinked = PostMedia.objects.create(
        post=None,
        r2_object_key="media/2026/12/fedcba9876543210fedcba9876543210-lobos.webp",
        public_url=media_url,
        width=2048,
        height=1365,
        blurhash="LEHV6nWB2yk8pyo0adR*.7kCMdnj",
    )
    post.content_markdown = f"Great visibility.\n\n![Point Lobos]({media_url})\n"

    req = RequestFactory().post(f"/admin/content/post/{post.id}/change/")
    req.user = superuser
    post_admin = PostAdmin(Post, AdminSite())
    post_admin.save_model(req, post, form=None, change=True)

    unlinked.refresh_from_db()
    assert unlinked.post_id == post.id


@pytest.mark.django_db
def test_seed_demo_data_command_is_idempotent_creates_media_and_supports_clear(
    tmp_path: Path,
) -> None:
    """seed_demo_data enforces DEBUG guard, seeds idempotently, and supports --clear."""
    from django.core.management import CommandError, call_command

    media_dir = tmp_path / "demo_media"

    # 1. Production safety guard blocks execution when DEBUG=False without --force.
    with override_settings(DEBUG=False):
        with pytest.raises(CommandError, match="DJANGO_DEBUG is false"):
            call_command("seed_demo_data", media_dir=str(media_dir))

    # 2. First seed populates categories, tags, published/draft/future posts, FTS5, and WebP files.
    with override_settings(DEBUG=True):
        call_command("seed_demo_data", media_dir=str(media_dir))

        assert Category.objects.count() == 5
        assert Tag.objects.count() == 10
        assert Post.objects.filter(slug__startswith="demo-").count() == 14
        assert Post.published.filter(slug__startswith="demo-").count() == 12
        assert not Post.published.filter(slug="demo-secret-draft-notes").exists()
        assert not Post.published.filter(slug="demo-future-expedition-plan").exists()

        # On This Day covers leap day 02-29 and FTS5 indexes published posts without leaking drafts.
        assert (
            Post.published.on_this_day("02-29").filter(slug="demo-leap-day-alpine-bivouac").exists()
        )
        assert (
            Post.published.search("car-camping-rav4")
            .filter(slug="demo-rav4-eastern-sierra-camp")
            .exists()
        )
        assert not Post.published.search("Secret Cave Survey").exists()

        # Pillow WebP files and 28-char Wolt 4x3 BlurHashes are generated on disk and in PostMedia.
        webp_files = list(media_dir.glob("*.webp"))
        assert len(webp_files) == 8
        assert all(p.stat().st_size > 100 for p in webp_files)
        demo_media = list(PostMedia.objects.filter(r2_object_key__startswith="media/demo/"))
        assert len(demo_media) >= 8
        assert all(len(m.blurhash) == 28 and m.width > 0 and m.height > 0 for m in demo_media)

        # 3. Re-running is strictly idempotent (zero duplicate posts or media rows).
        call_command("seed_demo_data", media_dir=str(media_dir))
        assert Post.objects.filter(slug__startswith="demo-").count() == 14
        assert PostMedia.objects.filter(r2_object_key__startswith="media/demo/").count() == len(
            demo_media
        )

        # 4. --clear deletes demo posts, demo PostMedia rows, and generated WebP files.
        call_command("seed_demo_data", clear=True, media_dir=str(media_dir))
        assert Post.objects.filter(slug__startswith="demo-").count() == 0
        assert PostMedia.objects.filter(r2_object_key__startswith="media/demo/").count() == 0
        assert list(media_dir.glob("*.webp")) == []


@pytest.mark.django_db
def test_studio_api_enforces_zero_trust_and_supports_full_authoring_lifecycle() -> None:
    """Private /api/studio/* endpoints enforce CF Access, keep drafts isolated, and support CRUD."""
    from unittest.mock import MagicMock, patch

    from django.test import Client

    client = Client()

    # 1. Without Cloudflare Access (DEBUG=False), even GET /api/studio/posts/ is blocked with 403.
    with override_settings(
        DEBUG=False,
        SECURE_SSL_REDIRECT=False,
        CF_ACCESS_TEAM_DOMAIN="garden.cloudflareaccess.com",
        CF_ACCESS_AUD="garden-aud-123",
        CF_ACCESS_BYPASS_LOCAL=False,
    ):
        assert client.get("/api/studio/posts/").status_code == 403
        assert (
            client.post(
                "/api/studio/categories/", data={}, content_type="application/json"
            ).status_code
            == 403
        )

    # 2. With local dev bypass enabled (DEBUG=True + CF_ACCESS_BYPASS_LOCAL=True), full CRUD works.
    with override_settings(
        DEBUG=True,
        SECURE_SSL_REDIRECT=False,
        CF_ACCESS_BYPASS_LOCAL=True,
        R2_BUCKET_NAME="garden-media",
        R2_ENDPOINT_URL="https://acct.r2.cloudflarestorage.com",
        R2_ACCESS_KEY_ID="r2-key",
        R2_SECRET_ACCESS_KEY="r2-secret",
        R2_PUBLIC_BASE_URL="https://media.example.com",
    ):
        studio_headers = {"X-Digital-Garden-Studio": "1"}

        # Mutating /api/studio/* calls without anti-CSRF header fail with 401.
        assert (
            client.post(
                "/api/studio/categories/",
                data={"name": "Blocked", "icon_key": "tent"},
                content_type="application/json",
            ).status_code
            == 401
        )

        # Category/tag names exceeding model max_length=50 are rejected with 422.
        assert (
            client.post(
                "/api/studio/categories/",
                data={"name": "A" * 51, "icon_key": "tent"},
                content_type="application/json",
                headers=studio_headers,
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/studio/tags/",
                data={"name": "B" * 51},
                content_type="application/json",
                headers=studio_headers,
            ).status_code
            == 422
        )

        # Create category and tag directly from /studio
        cat_res = client.post(
            "/api/studio/categories/",
            data={"name": "Travel", "icon_key": "tent"},
            content_type="application/json",
            headers=studio_headers,
        )
        assert cat_res.status_code == 201
        category_id = cat_res.json()["id"]
        assert cat_res.json()["slug"] == "travel"

        tag_res = client.post(
            "/api/studio/tags/",
            data={"name": "Kilimanjaro"},
            content_type="application/json",
            headers=studio_headers,
        )
        assert tag_res.status_code == 201
        tag_id = tag_res.json()["id"]
        assert tag_res.json()["slug"] == "kilimanjaro"

        # Unsafe cover_image_url schemes (javascript:, data:) are rejected with 422.
        assert (
            client.post(
                "/api/studio/posts/",
                data={
                    "title": "Bad Cover",
                    "category_id": category_id,
                    "content_markdown": "Test.",
                    "cover_image_url": "javascript:alert(1)",
                    "is_draft": True,
                },
                content_type="application/json",
                headers=studio_headers,
            ).status_code
            == 422
        )

        # Upload an unattached PostMedia before creating the post; Studio must link it on save.
        mock_boto_draft = MagicMock()
        mock_boto_draft.generate_presigned_url.return_value = "https://r2.signed.example/put-draft"
        with patch("content.api.boto3.client", return_value=mock_boto_draft):
            draft_presign = client.post(
                "/api/studio/media/presign/",
                data={
                    "filename": "draft-inline.webp",
                    "content_type": "image/webp",
                    "content_length": 4096,
                },
                content_type="application/json",
                headers=studio_headers,
            )
        assert draft_presign.status_code == 200
        draft_media = client.post(
            "/api/studio/media/",
            data={
                "post_id": None,
                "r2_object_key": draft_presign.json()["r2_object_key"],
                "width": 1200,
                "height": 800,
                "blurhash": "LEHV6nWB2yk8pyo0adR*.7kCMdnj",
                "alt_text": "Draft inline photo",
            },
            content_type="application/json",
            headers=studio_headers,
        )
        assert draft_media.status_code == 201
        draft_media_url = draft_media.json()["public_url"]

        # Create a draft post: visible in /api/studio/posts/ but hidden from public reads.
        create_res = client.post(
            "/api/studio/posts/",
            data={
                "title": "Lemosho Route Day 1",
                "category_id": category_id,
                "tag_ids": [tag_id],
                "content_markdown": (
                    f"# Rainforest Trail\n\nPacked the `brynje` mesh base layer.\n\n"
                    f"![Trail]({draft_media_url})"
                ),
                "is_draft": True,
                "published_local_date": "2027-01-28",
            },
            content_type="application/json",
            headers=studio_headers,
        )
        assert create_res.status_code == 201
        created = create_res.json()
        post_id = created["id"]
        assert created["slug"] == "lemosho-route-day-1"
        assert created["is_draft"] is True
        assert created["tags"][0]["slug"] == "kilimanjaro"
        assert any(m["public_url"] == draft_media_url for m in created["media_items"])

        studio_list = client.get("/api/studio/posts/?status=draft")
        assert studio_list.status_code == 200
        assert studio_list.json()["author_email"] == "local-dev@localhost"
        assert any(item["id"] == post_id for item in studio_list.json()["items"])

        # Public feed and FTS5 search must NOT return drafts
        assert client.get("/api/posts/").json()["items"] == []
        assert client.get("/api/search/?q=brynje").json()["items"] == []

        # Studio R2 presign + media registration works via CloudflareAccessAuth
        mock_boto = MagicMock()
        mock_boto.generate_presigned_url.return_value = "https://r2.signed.example/put"
        with patch("content.api.boto3.client", return_value=mock_boto):
            presign = client.post(
                "/api/studio/media/presign/",
                data={
                    "filename": "lemosho-gate.webp",
                    "content_type": "image/webp",
                    "content_length": 123456,
                },
                content_type="application/json",
                headers=studio_headers,
            )
        assert presign.status_code == 200
        r2_key = presign.json()["r2_object_key"]
        media_res = client.post(
            "/api/studio/media/",
            data={
                "post_id": post_id,
                "r2_object_key": r2_key,
                "width": 1600,
                "height": 900,
                "blurhash": "LEHV6nWB2yk8pyo0adR*.7kCMdnj",
                "alt_text": "Lemosho forest gate",
            },
            content_type="application/json",
            headers=studio_headers,
        )
        assert media_res.status_code == 201
        cover_url = media_res.json()["public_url"]

        # Publish the draft via PATCH (auto-sets published_at and keeps published_local_date)
        patch_res = client.patch(
            f"/api/studio/posts/{post_id}/",
            data={
                "is_draft": False,
                "cover_image_url": cover_url,
                "cover_blurhash": "LEHV6nWB2yk8pyo0adR*.7kCMdnj",
            },
            content_type="application/json",
            headers=studio_headers,
        )
        assert patch_res.status_code == 200
        updated = patch_res.json()
        assert updated["is_draft"] is False
        assert updated["published_at"] is not None
        assert updated["published_month_day"] == "01-28"
        assert updated["cover_image_url"] == cover_url

        # Now visible on public timeline, FTS5 search, and indexed On This Day
        assert len(client.get("/api/posts/?category=travel").json()["items"]) == 1
        assert len(client.get("/api/search/?q=brynje").json()["items"]) == 1
        assert len(client.get("/api/on-this-day/?month_day=01-28").json()["items"]) == 1

        # Delete entry cleanly from /studio
        del_res = client.delete(f"/api/studio/posts/{post_id}/", headers=studio_headers)
        assert del_res.status_code == 204
        assert client.get(f"/api/studio/posts/{post_id}/").status_code == 404
        assert client.get("/api/posts/").json()["items"] == []
