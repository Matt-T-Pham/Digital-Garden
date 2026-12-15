"""Pydantic schemas for Django Ninja public content endpoints and OpenAPI 3.1 generation."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from ninja import Schema


class CategoryOut(Schema):
    """Serialized primary content category."""

    id: int
    slug: str
    name: str
    icon_key: str


class TagOut(Schema):
    """Serialized granular taxonomy tag."""

    id: int
    slug: str
    name: str


class PostMediaOut(Schema):
    """Serialized Cloudflare R2 media asset metadata for Zero-CLS rendering."""

    id: int
    r2_object_key: str
    public_url: str
    width: int
    height: int
    blurhash: str
    alt_text: str | None = None
    camera_metadata_json: dict[str, Any] | None = None
    created_at: datetime


class PostSummaryOut(Schema):
    """Compact published post representation for feeds, search results, and archive views."""

    id: int
    title: str
    slug: str
    excerpt: str
    cover_image_url: str | None = None
    cover_blurhash: str | None = None
    category: CategoryOut
    tags: list[TagOut]
    published_at: datetime
    published_local_date: date
    published_month_day: str
    updated_at: datetime


class PostDetailOut(PostSummaryOut):
    """Full published post detail including raw Markdown and associated media metadata."""

    content_markdown: str
    media_items: list[PostMediaOut]


class PostFeedPageOut(Schema):
    """Cursor-paginated timeline feed response."""

    items: list[PostSummaryOut]
    next_cursor: str | None = None
    has_more: bool


class OnThisDayResponseOut(Schema):
    """Historical entries matching a specific MM-DD local calendar day."""

    month_day: str
    items: list[PostSummaryOut]


class SearchResponseOut(Schema):
    """Full-text search response backed by SQLite FTS5 Post_Search."""

    query: str
    items: list[PostSummaryOut]


class TaxonomyOut(Schema):
    """Available categories and tags for public archive filtering."""

    categories: list[CategoryOut]
    tags: list[TagOut]


class ErrorOut(Schema):
    """Standard error payload."""

    detail: str
