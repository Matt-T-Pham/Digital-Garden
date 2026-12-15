"""Public read-only Django Ninja API endpoints backed exclusively by Post.published."""

from __future__ import annotations

import base64
import json
from datetime import date, datetime

from django.db.models import Q, QuerySet
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Query, Router
from ninja.errors import HttpError

from content.models import Category, Post, Tag
from content.schemas import (
    ErrorOut,
    OnThisDayResponseOut,
    PostDetailOut,
    PostFeedPageOut,
    SearchResponseOut,
    TaxonomyOut,
)

router = Router(tags=["content"])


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
