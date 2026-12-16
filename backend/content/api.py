"""Django Ninja API endpoints for public content reads and authenticated R2 media uploads."""

from __future__ import annotations

import base64
import json
import re
import uuid
from datetime import date, datetime
from pathlib import PurePosixPath
from typing import Any

import boto3
from botocore.config import Config
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q, QuerySet
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import slugify
from ninja import Query, Router, Status
from ninja.errors import HttpError
from ninja.security import SessionAuth

from content.models import Category, Post, PostMedia, Tag
from content.schemas import (
    ErrorOut,
    OnThisDayResponseOut,
    PostDetailOut,
    PostFeedPageOut,
    PostMediaCreateIn,
    PostMediaOut,
    PresignMediaIn,
    PresignMediaOut,
    SearchResponseOut,
    TaxonomyOut,
)

router = Router(tags=["content"])

PRESIGN_EXPIRY_SECONDS = 60

ALLOWED_MEDIA_EXTENSIONS: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/avif": ".avif",
}

_R2_OBJECT_KEY_RE = re.compile(
    r"^media/\d{4}/\d{2}/[a-f0-9]{32}-[a-z0-9-]{1,60}\.(?:jpg|png|webp|avif)$"
)


class StaffSessionAuth(SessionAuth):
    """Require verified Cloudflare Access origin context and an authenticated staff session."""

    def authenticate(self, request: HttpRequest, key: str | None) -> Any | None:
        if getattr(request, "cf_access_claims", None) is None:
            return None
        user = super().authenticate(request, key)
        if user is None or not user.is_active or not user.is_staff:
            return None
        return user


staff_session_auth = StaffSessionAuth()


def _encode_cursor(published_at: datetime, post_id: int) -> str:
    payload = json.dumps(
        {"p": published_at.isoformat(), "i": post_id},
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def _decode_cursor(raw_cursor: str) -> tuple[datetime, int]:
    try:
        decoded = base64.urlsafe_b64decode(raw_cursor.encode("ascii"))
        data = json.loads(decoded.decode("utf-8"))
        if not isinstance(data, dict) or "p" not in data or "i" not in data:
            raise ValueError("Missing cursor fields")
        cursor_dt = datetime.fromisoformat(str(data["p"]))
        if timezone.is_naive(cursor_dt):
            raise ValueError("Cursor timestamp must be timezone-aware")
        cursor_id = int(data["i"])
        if cursor_id <= 0:
            raise ValueError("Cursor id must be positive")
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HttpError(400, "Invalid pagination cursor.") from exc
    return cursor_dt, cursor_id


def _validate_month_day(raw_month_day: str | None) -> str:
    if raw_month_day is None:
        return timezone.now().strftime("%m-%d")
    parts = raw_month_day.split("-")
    if len(parts) != 2 or len(parts[0]) != 2 or len(parts[1]) != 2:
        raise HttpError(400, "Invalid month_day; expected MM-DD.")
    try:
        month = int(parts[0])
        day = int(parts[1])
        # Use leap year 2024 so valid historical Feb 29 dates are accepted.
        date(2024, month, day)
    except ValueError as exc:
        raise HttpError(400, "Invalid month_day; expected a real MM-DD calendar date.") from exc
    return f"{month:02d}-{day:02d}"


def _build_r2_object_key(filename: str, content_type: str) -> str:
    extension = ALLOWED_MEDIA_EXTENSIONS.get(content_type)
    if extension is None:
        raise HttpError(400, f"Unsupported media MIME type: {content_type}")
    raw_stem = PurePosixPath(filename.replace("\\", "/")).stem
    safe_stem = slugify(raw_stem)[:60].strip("-") or "image"
    now = timezone.now()
    return f"media/{now:%Y/%m}/{uuid.uuid4().hex}-{safe_stem}{extension}"


def _validate_r2_object_key(r2_object_key: str) -> str:
    if not _R2_OBJECT_KEY_RE.match(r2_object_key):
        raise HttpError(400, "Invalid r2_object_key format.")
    return r2_object_key


def _get_r2_client_and_config() -> tuple[Any, str, str]:
    bucket = settings.R2_BUCKET_NAME.strip()
    endpoint_url = settings.R2_ENDPOINT_URL.strip()
    access_key = settings.R2_ACCESS_KEY_ID.strip()
    secret_key = settings.R2_SECRET_ACCESS_KEY.strip()
    public_base_url = settings.R2_PUBLIC_BASE_URL.strip().rstrip("/")

    missing = [
        name
        for name, value in (
            ("R2_BUCKET_NAME", bucket),
            ("R2_ENDPOINT_URL", endpoint_url),
            ("R2_ACCESS_KEY_ID", access_key),
            ("R2_SECRET_ACCESS_KEY", secret_key),
            ("R2_PUBLIC_BASE_URL", public_base_url),
        )
        if not value
    ]
    if missing:
        raise HttpError(
            503,
            "Cloudflare R2 upload storage is not configured.",
        )

    client = boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="auto",
        config=Config(signature_version="s3v4"),
    )
    return client, bucket, public_base_url


def _base_published_queryset() -> QuerySet[Post]:
    return Post.published.select_related("category").prefetch_related("tags")


@router.get(
    "/posts/",
    response={200: PostFeedPageOut, 400: ErrorOut},
    operation_id="list_posts",
)
def list_posts(
    request: HttpRequest,
    category: str | None = Query(None, description="Filter by category slug."),
    tag: str | None = Query(None, description="Filter by tag slug."),
    cursor: str | None = Query(None, description="Opaque keyset cursor from previous page."),
    limit: int = Query(20, ge=1, le=50, description="Maximum posts returned per page."),
) -> PostFeedPageOut:
    """Return cursor-paginated published posts ordered chronologically newest-first."""
    qs = _base_published_queryset()

    if category:
        qs = qs.filter(category__slug=category)
    if tag:
        qs = qs.filter(tags__slug=tag).distinct()
    if cursor:
        cursor_dt, cursor_id = _decode_cursor(cursor)
        qs = qs.filter(Q(published_at__lt=cursor_dt) | Q(published_at=cursor_dt, id__lt=cursor_id))

    rows = list(qs.order_by("-published_at", "-id")[: limit + 1])
    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = (
        _encode_cursor(items[-1].published_at, items[-1].id)
        if has_more and items and items[-1].published_at is not None
        else None
    )
    return PostFeedPageOut(items=items, next_cursor=next_cursor, has_more=has_more)


@router.get(
    "/posts/{slug}/",
    response={200: PostDetailOut, 404: ErrorOut},
    operation_id="get_post",
)
def get_post(request: HttpRequest, slug: str) -> Post:
    """Return a single published post by slug with Markdown body and media metadata."""
    return get_object_or_404(
        _base_published_queryset().prefetch_related("media_items"),
        slug=slug,
    )


@router.get(
    "/taxonomy/",
    response=TaxonomyOut,
    operation_id="list_taxonomy",
)
def list_taxonomy(request: HttpRequest) -> TaxonomyOut:
    """Return all categories and tags ordered alphabetically for archive filter controls."""
    return TaxonomyOut(
        categories=list(Category.objects.all()),
        tags=list(Tag.objects.all()),
    )


@router.get(
    "/on-this-day/",
    response={200: OnThisDayResponseOut, 400: ErrorOut},
    operation_id="list_on_this_day",
)
def list_on_this_day(
    request: HttpRequest,
    month_day: str | None = Query(
        None,
        description="Local MM-DD calendar date (defaults to current UTC MM-DD).",
    ),
) -> OnThisDayResponseOut:
    """Return published posts matching the indexed published_month_day generated column."""
    target_month_day = _validate_month_day(month_day)
    items = list(
        Post.published.on_this_day(target_month_day)
        .select_related("category")
        .prefetch_related("tags")
        .order_by("-published_at", "-id")
    )
    return OnThisDayResponseOut(month_day=target_month_day, items=items)


@router.get(
    "/search/",
    response=SearchResponseOut,
    operation_id="search_posts",
)
def search_posts(
    request: HttpRequest,
    q: str = Query(..., min_length=1, max_length=200, description="Full-text search query."),
    category: str | None = Query(None, description="Optional category slug filter."),
    tag: str | None = Query(None, description="Optional tag slug filter."),
    limit: int = Query(20, ge=1, le=50, description="Maximum ranked matches to return."),
) -> SearchResponseOut:
    """Run sanitized BM25-ranked SQLite FTS5 search strictly over published posts."""
    qs = Post.published.search(q).select_related("category").prefetch_related("tags")
    if category:
        qs = qs.filter(category__slug=category)
    if tag:
        qs = qs.filter(tags__slug=tag).distinct()
    return SearchResponseOut(query=q, items=list(qs[:limit]))


@router.post(
    "/media/presign/",
    auth=staff_session_auth,
    response={200: PresignMediaOut, 400: ErrorOut, 401: ErrorOut, 503: ErrorOut},
    tags=["media"],
    operation_id="presign_media_upload",
)
def presign_media_upload(
    request: HttpRequest,
    payload: PresignMediaIn,
) -> PresignMediaOut:
    """Issue a 60-second pre-signed Cloudflare R2 PUT URL bound to MIME type and byte length."""
    max_bytes = int(settings.R2_MAX_UPLOAD_BYTES)
    if payload.content_length > max_bytes:
        raise HttpError(
            400,
            f"Upload exceeds maximum allowed size of {max_bytes} bytes.",
        )

    client, bucket, public_base_url = _get_r2_client_and_config()
    r2_object_key = _build_r2_object_key(payload.filename, payload.content_type)
    upload_url = client.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": bucket,
            "Key": r2_object_key,
            "ContentType": payload.content_type,
            "ContentLength": payload.content_length,
        },
        ExpiresIn=PRESIGN_EXPIRY_SECONDS,
        HttpMethod="PUT",
    )
    return PresignMediaOut(
        upload_url=upload_url,
        r2_object_key=r2_object_key,
        public_url=f"{public_base_url}/{r2_object_key}",
        expires_in=PRESIGN_EXPIRY_SECONDS,
        required_headers={"Content-Type": payload.content_type},
    )


@router.post(
    "/media/",
    auth=staff_session_auth,
    response={
        201: PostMediaOut,
        400: ErrorOut,
        401: ErrorOut,
        404: ErrorOut,
        409: ErrorOut,
        503: ErrorOut,
    },
    tags=["media"],
    operation_id="register_post_media",
)
def register_post_media(
    request: HttpRequest,
    payload: PostMediaCreateIn,
) -> Status[PostMedia]:
    """Persist Zero-CLS dimensions, BlurHash, and allowlisted camera metadata after R2 upload."""
    public_base_url = settings.R2_PUBLIC_BASE_URL.strip().rstrip("/")
    if not public_base_url:
        raise HttpError(503, "Cloudflare R2 public base URL is not configured.")

    r2_object_key = _validate_r2_object_key(payload.r2_object_key)
    post: Post | None = None
    if payload.post_id is not None:
        post = get_object_or_404(Post.objects, pk=payload.post_id)

    camera_metadata = (
        payload.camera_metadata_json.model_dump(exclude_none=True) or None
        if payload.camera_metadata_json is not None
        else None
    )
    alt_text = payload.alt_text.strip() if payload.alt_text is not None else None
    if alt_text == "":
        alt_text = None

    try:
        with transaction.atomic():
            media = PostMedia.objects.create(
                post=post,
                r2_object_key=r2_object_key,
                public_url=f"{public_base_url}/{r2_object_key}",
                width=payload.width,
                height=payload.height,
                blurhash=payload.blurhash.strip(),
                alt_text=alt_text,
                camera_metadata_json=camera_metadata,
            )
    except IntegrityError as exc:
        raise HttpError(409, "Media object key is already registered.") from exc

    return Status(201, media)
