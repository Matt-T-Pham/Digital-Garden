"""Pydantic schemas for Django Ninja content endpoints and OpenAPI 3.1 generation."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from ninja import Schema
from pydantic import ConfigDict, Field

AllowedMediaMimeType = Literal[
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/avif",
]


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


class CameraMetadataIn(Schema):
    """Strict allowlist of non-sensitive camera exposure fields extracted before EXIF scrubbing."""

    model_config = ConfigDict(extra="forbid")

    make: str | None = Field(default=None, max_length=80)
    model: str | None = Field(default=None, max_length=120)
    lens_model: str | None = Field(default=None, max_length=120)
    focal_length_mm: float | None = Field(default=None, gt=0, le=5000)
    aperture_f: float | None = Field(default=None, gt=0, le=128)
    shutter_speed: str | None = Field(default=None, max_length=32)
    iso: int | None = Field(default=None, gt=0, le=4096000)


class PresignMediaIn(Schema):
    """Request payload for generating a scoped 60-second Cloudflare R2 PUT URL."""

    filename: str = Field(..., min_length=1, max_length=200)
    content_type: AllowedMediaMimeType
    content_length: int = Field(..., gt=0)


class PresignMediaOut(Schema):
    """Scoped 60-second pre-signed Cloudflare R2 PUT URL and derived asset paths."""

    upload_url: str
    r2_object_key: str
    public_url: str
    expires_in: int
    required_headers: dict[str, str]


class PostMediaCreateIn(Schema):
    """Metadata payload recorded in Post_Media after direct browser upload to Cloudflare R2."""

    post_id: int | None = Field(default=None, gt=0)
    r2_object_key: str = Field(..., min_length=8, max_length=300)
    width: int = Field(..., gt=0, le=20000)
    height: int = Field(..., gt=0, le=20000)
    blurhash: str = Field(..., min_length=6, max_length=100)
    alt_text: str | None = Field(default=None, max_length=300)
    camera_metadata_json: CameraMetadataIn | None = None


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
