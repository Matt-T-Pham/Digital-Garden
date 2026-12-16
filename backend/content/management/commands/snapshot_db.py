"""Django management command to create a cold SQLite snapshot via VACUUM INTO and upload to R2."""

from __future__ import annotations

import gzip
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser


def create_verified_snapshot(source_db: Path, destination_db: Path) -> None:
    """Execute SQLite VACUUM INTO and verify integrity of the resulting snapshot."""
    if not source_db.exists():
        raise CommandError(f"Source SQLite database not found: {source_db}")

    source_conn = sqlite3.connect(str(source_db), timeout=5.0)
    try:
        source_conn.execute("PRAGMA busy_timeout = 5000;")
        source_conn.execute("VACUUM INTO ?", (str(destination_db),))
    finally:
        source_conn.close()

    verify_conn = sqlite3.connect(str(destination_db), timeout=5.0)
    try:
        row = verify_conn.execute("PRAGMA integrity_check;").fetchone()
        if not row or row[0] != "ok":
            raise CommandError(f"Snapshot integrity check failed: {row}")
    finally:
        verify_conn.close()


def compress_snapshot(raw_snapshot: Path, archive_path: Path) -> None:
    """Stream-compress the raw SQLite snapshot with gzip."""
    with raw_snapshot.open("rb") as src, gzip.open(archive_path, "wb", compresslevel=6) as dst:
        shutil.copyfileobj(src, dst, length=1024 * 1024)


def upload_snapshot_to_r2(archive_path: Path, object_key: str, bucket: str) -> None:
    """Upload the compressed snapshot archive to Cloudflare R2 using S3v4 signing."""
    endpoint_url = settings.R2_ENDPOINT_URL
    access_key = settings.R2_ACCESS_KEY_ID
    secret_key = settings.R2_SECRET_ACCESS_KEY

    missing = [
        name
        for name, value in (
            ("R2_BUCKET_NAME", bucket),
            ("R2_ENDPOINT_URL / R2_ACCOUNT_ID", endpoint_url),
            ("R2_ACCESS_KEY_ID", access_key),
            ("R2_SECRET_ACCESS_KEY", secret_key),
        )
        if not value
    ]
    if missing:
        raise CommandError(
            "Missing required Cloudflare R2 configuration for snapshot upload: "
            + ", ".join(missing)
        )

    client = boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="auto",
        config=Config(signature_version="s3v4"),
    )
    client.upload_file(
        str(archive_path),
        bucket,
        object_key,
        ExtraArgs={"ContentType": "application/gzip"},
    )


class Command(BaseCommand):
    """Create a defragmented, gzip-compressed SQLite cold snapshot and archive it to R2."""

    help = "Run SQLite VACUUM INTO, verify integrity, gzip-compress, and upload snapshot to R2."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--db-path",
            default=str(settings.SQLITE_DB_PATH),
            help="Path to the source SQLite database file (defaults to SQLITE_DB_PATH).",
        )
        parser.add_argument(
            "--prefix",
            default="snapshots/cold",
            help="Object key prefix inside the R2 bucket.",
        )
        parser.add_argument(
            "--bucket",
            default=settings.R2_BUCKET_NAME,
            help="Target Cloudflare R2 bucket name (defaults to R2_BUCKET_NAME).",
        )
        parser.add_argument(
            "--local-only",
            action="store_true",
            help="Write the compressed snapshot locally without uploading to Cloudflare R2.",
        )
        parser.add_argument(
            "--output-dir",
            default="",
            help="Directory to store the compressed snapshot when --local-only is set.",
        )

    def handle(self, *args: Any, **options: Any) -> str:
        raw_db_path = str(options["db_path"])
        if raw_db_path == ":memory:" or "mode=memory" in raw_db_path:
            raise CommandError("Cannot run snapshot_db against an in-memory SQLite database.")
        source_db = Path(raw_db_path).resolve()
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        archive_name = f"db-{timestamp}.sqlite3.gz"
        prefix = options["prefix"].strip("/")
        object_key = f"{prefix}/{archive_name}" if prefix else archive_name

        with tempfile.TemporaryDirectory(prefix="dg-snapshot-") as tmpdir:
            tmp_path = Path(tmpdir)
            raw_snapshot = tmp_path / "snapshot.sqlite3"
            archive_path = tmp_path / archive_name

            create_verified_snapshot(source_db, raw_snapshot)
            compress_snapshot(raw_snapshot, archive_path)
            size_bytes = archive_path.stat().st_size

            if options["local_only"]:
                output_dir = (
                    Path(options["output_dir"]).resolve()
                    if options["output_dir"]
                    else source_db.parent
                )
                output_dir.mkdir(parents=True, exist_ok=True)
                final_path = output_dir / archive_name
                shutil.move(str(archive_path), str(final_path))
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Local cold snapshot written: {final_path} ({size_bytes} bytes)"
                    )
                )
                return str(final_path)

            bucket = options["bucket"]
            upload_snapshot_to_r2(archive_path, object_key, bucket)
            self.stdout.write(
                self.style.SUCCESS(
                    f"Uploaded cold snapshot to r2://{bucket}/{object_key} ({size_bytes} bytes)"
                )
            )
            return object_key
