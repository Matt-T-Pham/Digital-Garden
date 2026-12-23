"""Core taxonomy, post, and media models aligned with PRD Section 7.3."""

from __future__ import annotations

import re
from typing import Any

from django.db import models
from django.utils import timezone

from content.managers import PublishedPostManager

_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_DIRECTIVE_FENCE_RE = re.compile(r"^\s*:{3,}.*$", re.MULTILINE)
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_BLOCK_MARKER_RE = re.compile(r"^\s*(?:#{1,6}\s+|>\s*|[-*+]\s+)", re.MULTILINE)
_EMPHASIS_RE = re.compile(r"(\*\*|__|~~|\*)")
_WHITESPACE_RE = re.compile(r"\s+")


def generate_plain_excerpt(markdown_text: str, max_length: int = 500) -> str:
    """Collapse Markdown body into a clean plain-text excerpt bounded by max_length."""
    text = _FENCED_CODE_RE.sub(" ", markdown_text)
    text = _DIRECTIVE_FENCE_RE.sub(" ", text)
    text = _IMAGE_RE.sub(" ", text)
    text = _LINK_RE.sub(r"\1", text)
    text = _INLINE_CODE_RE.sub(r"\1", text)
    text = _HTML_TAG_RE.sub(" ", text)
    text = _BLOCK_MARKER_RE.sub(" ", text)
    text = _EMPHASIS_RE.sub("", text)
    normalized = _WHITESPACE_RE.sub(" ", text).strip()
    if len(normalized) <= max_length:
        return normalized
    return normalized[: max_length - 1].rstrip() + "…"


class StrftimeMonthDay(models.Func):
    """Deterministic SQLite strftime('%m-%d', ...) expression for stored generated columns."""

    function = "strftime"
    output_field = models.CharField(max_length=5)


class Category(models.Model):
    """Primary content category (e.g., engineering, scuba, jiu-jitsu, photography)."""

    slug = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=50)
    icon_key = models.CharField(max_length=50)

    class Meta:
        db_table = "Category"
        verbose_name_plural = "categories"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Tag(models.Model):
    """Granular metadata tag (e.g., software-architecture, car-camping-rav4)."""

    slug = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=50)

    class Meta:
        db_table = "Tag"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Post(models.Model):
    """Markdown-authored portfolio entry or digital garden field log."""

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True)
    excerpt = models.CharField(max_length=500, blank=True, default="")
    content_markdown = models.TextField()
    cover_image_url = models.TextField(blank=True, null=True)
    cover_blurhash = models.CharField(max_length=100, blank=True, null=True)
    category = models.ForeignKey(
        Category,
        on_delete=models.RESTRICT,
        related_name="posts",
    )
    tags = models.ManyToManyField(
        Tag,
        through="PostTag",
        related_name="posts",
        blank=True,
    )
    published_at = models.DateTimeField(blank=True, null=True)
    published_local_date = models.DateField(blank=True, null=True)
    published_month_day = models.GeneratedField(
        expression=StrftimeMonthDay(models.Value("%m-%d"), models.F("published_local_date")),
        output_field=models.CharField(max_length=5, null=True),
        db_persist=True,
    )
    updated_at = models.DateTimeField(auto_now=True)
    is_draft = models.BooleanField(default=True)

    objects = models.Manager()
    published = PublishedPostManager()

    class Meta:
        db_table = "Post"
        ordering = ["-published_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(is_draft=True)
                    | (
                        models.Q(published_at__isnull=False)
                        & models.Q(published_local_date__isnull=False)
                    )
                ),
                name="chk_post_published_dates_required",
            ),
        ]
        indexes = [
            models.Index(
                fields=["is_draft", "-published_at"],
                name="idx_post_published_feed",
            ),
            models.Index(
                fields=["is_draft", "category", "-published_at"],
                name="idx_post_category",
            ),
            models.Index(
                fields=["is_draft", "published_month_day", "-published_at"],
                name="idx_post_on_this_day",
            ),
        ]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._loaded_content_markdown: str | None = self.__dict__.get("content_markdown")
        self._loaded_excerpt: str | None = self.__dict__.get("excerpt")

    def refresh_from_db(self, *args: Any, **kwargs: Any) -> None:
        super().refresh_from_db(*args, **kwargs)
        if "content_markdown" in self.__dict__:
            self._loaded_content_markdown = self.__dict__["content_markdown"]
        if "excerpt" in self.__dict__:
            self._loaded_excerpt = self.__dict__["excerpt"]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if "content_markdown" in self.__dict__ and "excerpt" in self.__dict__:
            previous_auto = (
                generate_plain_excerpt(self._loaded_content_markdown)
                if self._loaded_content_markdown
                else ""
            )
            should_recompute = not self.excerpt or (
                self._loaded_content_markdown is not None
                and self.content_markdown != self._loaded_content_markdown
                and self.excerpt == self._loaded_excerpt
                and self._loaded_excerpt == previous_auto
            )
            if should_recompute:
                self.excerpt = (
                    generate_plain_excerpt(self.content_markdown) if self.content_markdown else ""
                )
                update_fields = kwargs.get("update_fields")
                if update_fields is not None and "excerpt" not in update_fields:
                    kwargs["update_fields"] = [*update_fields, "excerpt"]
        super().save(*args, **kwargs)
        if "content_markdown" in self.__dict__:
            self._loaded_content_markdown = self.__dict__["content_markdown"]
        if "excerpt" in self.__dict__:
            self._loaded_excerpt = self.__dict__["excerpt"]

    def __str__(self) -> str:
        return self.title


class PostTag(models.Model):
    """Explicit join table between Post and Tag matching PRD Post_Tag indexing."""

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="post_tags")
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE, related_name="tag_posts")

    class Meta:
        db_table = "Post_Tag"
        constraints = [
            models.UniqueConstraint(fields=["post", "tag"], name="uq_post_tag"),
        ]
        indexes = [
            models.Index(fields=["tag", "post"], name="idx_post_tag_lookup"),
        ]

    def __str__(self) -> str:
        return f"{self.post_id}:{self.tag_id}"


class PostMedia(models.Model):
    """Cloudflare R2 media asset metadata with Zero-CLS dimensions and BlurHash."""

    post = models.ForeignKey(
        Post,
        on_delete=models.SET_NULL,
        related_name="media_items",
        blank=True,
        null=True,
    )
    r2_object_key = models.TextField(unique=True)
    public_url = models.TextField()
    width = models.IntegerField()
    height = models.IntegerField()
    blurhash = models.CharField(max_length=100)
    alt_text = models.CharField(max_length=300, blank=True, null=True)
    camera_metadata_json = models.JSONField(blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "Post_Media"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(width__gt=0, height__gt=0),
                name="chk_post_media_positive_dimensions",
            ),
        ]

    def __str__(self) -> str:
        return self.r2_object_key


def link_unattached_post_media(post: Post) -> int:
    """Attach unlinked PostMedia rows referenced in cover_image_url or content_markdown."""
    unlinked_ids = [
        media.id
        for media in PostMedia.objects.filter(post__isnull=True).only("id", "public_url")
        if media.public_url
        and (
            media.public_url == post.cover_image_url
            or media.public_url in (post.content_markdown or "")
        )
    ]
    if not unlinked_ids:
        return 0
    return PostMedia.objects.filter(id__in=unlinked_ids, post__isnull=True).update(post=post)
