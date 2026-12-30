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
from ninja.security import APIKeyHeader, SessionAuth

from content.models import Category, Post, PostMedia, PostTag, Tag, link_unattached_post_media
from content.schemas import (
    CategoryOut,
    ErrorOut,
    OnThisDayResponseOut,
    PostDetailOut,
    PostFeedPageOut,
    PostMediaCreateIn,
    PostMediaOut,
    PresignMediaIn,
    PresignMediaOut,
    SearchResponseOut,
    StudioCategoryCreateIn,
    StudioPostCreateIn,
    StudioPostListOut,
    StudioPostOut,
    StudioPostUpdateIn,
    StudioTagCreateIn,
    TagOut,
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


class CloudflareAccessAuth(APIKeyHeader):
    """Require verified Cloudflare Access origin claims populated by CloudflareAccessMiddleware."""

    param_name = "Cf-Access-Jwt-Assertion"

    def authenticate(self, request: HttpRequest, key: str | None) -> Any | None:
        if getattr(request, "cf_access_claims", None) is None:
            return None
        if (request.method or "GET").upper() not in {"GET", "HEAD", "OPTIONS"}:
            if request.headers.get("X-Digital-Garden-Studio") != "1":
                return None
        return getattr(request, "cf_access_email", None) or "cf-access-owner"


staff_session_auth = StaffSessionAuth()
cf_access_auth = CloudflareAccessAuth()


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


def _create_presigned_upload(payload: PresignMediaIn) -> PresignMediaOut:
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


def _create_post_media(payload: PostMediaCreateIn) -> Status[PostMedia]:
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


def _studio_post_queryset() -> QuerySet[Post]:
    return Post.objects.select_related("category").prefetch_related("tags", "media_items")


def _resolve_unique_post_slug(
    title: str,
    explicit_slug: str | None,
    *,
    exclude_post_id: int | None = None,
) -> str:
    if explicit_slug is not None and explicit_slug.strip():
        candidate = slugify(explicit_slug.strip())[:200]
        if not candidate:
            raise HttpError(400, "Slug must contain URL-safe letters or numbers.")
        qs = Post.objects.filter(slug=candidate)
        if exclude_post_id is not None:
            qs = qs.exclude(pk=exclude_post_id)
        if qs.exists():
            raise HttpError(409, f"A post with slug '{candidate}' already exists.")
        return candidate

    base_slug = slugify(title)[:180].strip("-") or "field-log"
    candidate = base_slug
    suffix = 2
    while True:
        qs = Post.objects.filter(slug=candidate)
        if exclude_post_id is not None:
            qs = qs.exclude(pk=exclude_post_id)
        if not qs.exists():
            return candidate
        candidate = f"{base_slug[:188]}-{suffix}"
        suffix += 1


def _sync_post_tags(post: Post, tag_ids: list[int]) -> None:
    unique_ids = list(dict.fromkeys(tag_ids))
    if unique_ids:
        existing_ids = set(Tag.objects.filter(id__in=unique_ids).values_list("id", flat=True))
        missing = [tid for tid in unique_ids if tid not in existing_ids]
        if missing:
            raise HttpError(400, f"Unknown tag IDs: {missing}")

    PostTag.objects.filter(post=post).delete()
    if unique_ids:
        PostTag.objects.bulk_create([PostTag(post=post, tag_id=tid) for tid in unique_ids])


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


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
    return _create_presigned_upload(payload)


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
    return _create_post_media(payload)


@router.get(
    "/studio/posts/",
    auth=cf_access_auth,
    response={200: StudioPostListOut, 401: ErrorOut, 403: ErrorOut},
    tags=["studio"],
    operation_id="studio_list_posts",
)
def studio_list_posts(
    request: HttpRequest,
    status: str = Query("all", description="Filter: all, draft, published, or scheduled."),
    category: str | None = Query(None, description="Optional category slug filter."),
) -> StudioPostListOut:
    """List all entries (drafts, scheduled, and published) for the private Studio owner."""
    qs = Post.objects.select_related("category").prefetch_related("tags")
    now = timezone.now()
    normalized_status = status.strip().lower()
    if normalized_status == "draft":
        qs = qs.filter(is_draft=True)
    elif normalized_status == "published":
        qs = qs.filter(is_draft=False, published_at__lte=now)
    elif normalized_status == "scheduled":
        qs = qs.filter(is_draft=False, published_at__gt=now)

    if category:
        qs = qs.filter(category__slug=category)

    items = list(qs.order_by("-updated_at", "-id")[:200])
    author_email = getattr(request, "cf_access_email", None) or None
    return StudioPostListOut(items=items, author_email=author_email)


@router.get(
    "/studio/posts/{post_id}/",
    auth=cf_access_auth,
    response={200: StudioPostOut, 401: ErrorOut, 403: ErrorOut, 404: ErrorOut},
    tags=["studio"],
    operation_id="studio_get_post",
)
def studio_get_post(request: HttpRequest, post_id: int) -> Post:
    """Fetch a single entry by ID (including drafts) for editing in /studio."""
    return get_object_or_404(_studio_post_queryset(), pk=post_id)


@router.post(
    "/studio/posts/",
    auth=cf_access_auth,
    response={
        201: StudioPostOut,
        400: ErrorOut,
        401: ErrorOut,
        403: ErrorOut,
        404: ErrorOut,
        409: ErrorOut,
    },
    tags=["studio"],
    operation_id="studio_create_post",
)
def studio_create_post(
    request: HttpRequest,
    payload: StudioPostCreateIn,
) -> Status[Post]:
    """Create a new draft or published field log from /studio."""
    title = payload.title.strip()
    if not title:
        raise HttpError(400, "Title cannot be blank.")

    category = get_object_or_404(Category.objects, pk=payload.category_id)
    slug = _resolve_unique_post_slug(title, payload.slug)

    published_at = payload.published_at
    published_local_date = payload.published_local_date
    if not payload.is_draft:
        if published_at is None:
            published_at = timezone.now()
        if timezone.is_naive(published_at):
            published_at = timezone.make_aware(published_at, timezone.get_current_timezone())
        if published_local_date is None:
            published_local_date = published_at.date()
    elif published_at is not None and timezone.is_naive(published_at):
        published_at = timezone.make_aware(published_at, timezone.get_current_timezone())

    try:
        with transaction.atomic():
            post = Post.objects.create(
                title=title,
                slug=slug,
                category=category,
                content_markdown=payload.content_markdown,
                excerpt=(payload.excerpt or "").strip(),
                cover_image_url=_normalize_optional_text(payload.cover_image_url),
                cover_blurhash=_normalize_optional_text(payload.cover_blurhash),
                is_draft=payload.is_draft,
                published_at=published_at,
                published_local_date=published_local_date,
            )
            _sync_post_tags(post, payload.tag_ids)
            link_unattached_post_media(post)
    except IntegrityError as exc:
        raise HttpError(
            409, "Could not create post due to a uniqueness or date constraint."
        ) from exc

    hydrated = _studio_post_queryset().get(pk=post.pk)
    return Status(201, hydrated)


@router.patch(
    "/studio/posts/{post_id}/",
    auth=cf_access_auth,
    response={
        200: StudioPostOut,
        400: ErrorOut,
        401: ErrorOut,
        403: ErrorOut,
        404: ErrorOut,
        409: ErrorOut,
    },
    tags=["studio"],
    operation_id="studio_update_post",
)
def studio_update_post(
    request: HttpRequest,
    post_id: int,
    payload: StudioPostUpdateIn,
) -> Post:
    """Update, draft, schedule, or publish an existing entry from /studio."""
    post = get_object_or_404(Post.objects, pk=post_id)
    fields_set = payload.model_fields_set

    if "title" in fields_set and payload.title is not None:
        cleaned_title = payload.title.strip()
        if not cleaned_title:
            raise HttpError(400, "Title cannot be blank.")
        post.title = cleaned_title

    if "slug" in fields_set:
        post.slug = _resolve_unique_post_slug(
            post.title,
            payload.slug,
            exclude_post_id=post.pk,
        )

    if "category_id" in fields_set and payload.category_id is not None:
        post.category = get_object_or_404(Category.objects, pk=payload.category_id)

    if "content_markdown" in fields_set and payload.content_markdown is not None:
        post.content_markdown = payload.content_markdown

    if "excerpt" in fields_set:
        post.excerpt = (payload.excerpt or "").strip()

    if "cover_image_url" in fields_set:
        post.cover_image_url = _normalize_optional_text(payload.cover_image_url)

    if "cover_blurhash" in fields_set:
        post.cover_blurhash = _normalize_optional_text(payload.cover_blurhash)

    if "is_draft" in fields_set and payload.is_draft is not None:
        post.is_draft = payload.is_draft

    if "published_at" in fields_set:
        next_published_at = payload.published_at
        if next_published_at is not None and timezone.is_naive(next_published_at):
            next_published_at = timezone.make_aware(
                next_published_at,
                timezone.get_current_timezone(),
            )
        post.published_at = next_published_at

    if "published_local_date" in fields_set:
        post.published_local_date = payload.published_local_date

    if not post.is_draft:
        if post.published_at is None:
            post.published_at = timezone.now()
        if post.published_local_date is None:
            post.published_local_date = post.published_at.date()

    try:
        with transaction.atomic():
            post.save()
            if "tag_ids" in fields_set and payload.tag_ids is not None:
                _sync_post_tags(post, payload.tag_ids)
            link_unattached_post_media(post)
    except IntegrityError as exc:
        raise HttpError(
            409, "Could not update post due to a uniqueness or date constraint."
        ) from exc

    return _studio_post_queryset().get(pk=post.pk)


@router.delete(
    "/studio/posts/{post_id}/",
    auth=cf_access_auth,
    response={204: None, 401: ErrorOut, 403: ErrorOut, 404: ErrorOut},
    tags=["studio"],
    operation_id="studio_delete_post",
)
def studio_delete_post(request: HttpRequest, post_id: int) -> Status[None]:
    """Delete an entry cleanly from /studio."""
    post = get_object_or_404(Post.objects, pk=post_id)
    post.delete()
    return Status(204, None)


@router.post(
    "/studio/categories/",
    auth=cf_access_auth,
    response={201: CategoryOut, 400: ErrorOut, 401: ErrorOut, 403: ErrorOut, 409: ErrorOut},
    tags=["studio"],
    operation_id="studio_create_category",
)
def studio_create_category(
    request: HttpRequest,
    payload: StudioCategoryCreateIn,
) -> Status[Category]:
    """Create a new top-level category (e.g. Travel, Projects) from /studio."""
    name = payload.name.strip()
    if not name:
        raise HttpError(400, "Category name cannot be blank.")
    slug = slugify((payload.slug or name).strip())[:50]
    if not slug:
        raise HttpError(400, "Category slug must contain URL-safe letters or numbers.")
    icon_key = payload.icon_key.strip() or "folder"
    try:
        with transaction.atomic():
            category = Category.objects.create(name=name, slug=slug, icon_key=icon_key)
    except IntegrityError as exc:
        raise HttpError(409, f"Category '{name}' or slug '{slug}' already exists.") from exc
    return Status(201, category)


@router.post(
    "/studio/tags/",
    auth=cf_access_auth,
    response={201: TagOut, 400: ErrorOut, 401: ErrorOut, 403: ErrorOut, 409: ErrorOut},
    tags=["studio"],
    operation_id="studio_create_tag",
)
def studio_create_tag(
    request: HttpRequest,
    payload: StudioTagCreateIn,
) -> Status[Tag]:
    """Create a new granular tag (e.g. kilimanjaro, diy) from /studio."""
    name = payload.name.strip()
    if not name:
        raise HttpError(400, "Tag name cannot be blank.")
    slug = slugify((payload.slug or name).strip())[:50]
    if not slug:
        raise HttpError(400, "Tag slug must contain URL-safe letters or numbers.")
    try:
        with transaction.atomic():
            tag = Tag.objects.create(name=name, slug=slug)
    except IntegrityError as exc:
        raise HttpError(409, f"Tag '{name}' or slug '{slug}' already exists.") from exc
    return Status(201, tag)


@router.post(
    "/studio/media/presign/",
    auth=cf_access_auth,
    response={200: PresignMediaOut, 400: ErrorOut, 401: ErrorOut, 403: ErrorOut, 503: ErrorOut},
    tags=["studio"],
    operation_id="studio_presign_media_upload",
)
def studio_presign_media_upload(
    request: HttpRequest,
    payload: PresignMediaIn,
) -> PresignMediaOut:
    """Issue a 60-second pre-signed Cloudflare R2 PUT URL for the /studio EXIF uploader."""
    return _create_presigned_upload(payload)


@router.post(
    "/studio/media/",
    auth=cf_access_auth,
    response={
        201: PostMediaOut,
        400: ErrorOut,
        401: ErrorOut,
        403: ErrorOut,
        404: ErrorOut,
        409: ErrorOut,
        503: ErrorOut,
    },
    tags=["studio"],
    operation_id="studio_register_post_media",
)
def studio_register_post_media(
    request: HttpRequest,
    payload: PostMediaCreateIn,
) -> Status[PostMedia]:
    """Persist Zero-CLS dimensions, BlurHash, and allowlisted camera metadata from /studio."""
    return _create_post_media(payload)
