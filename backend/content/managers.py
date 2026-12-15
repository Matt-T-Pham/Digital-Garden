"""Custom ORM managers and querysets enforcing default-safe draft isolation and FTS5 search."""

from __future__ import annotations

import re

from django.db import connections, models
from django.utils import timezone

_WORD_CHAR_RE = re.compile(r"\w")


def sanitize_fts5_query(raw_query: str) -> str:
    """Convert raw user search input into safe quoted SQLite FTS5 literal tokens."""
    tokens: list[str] = []
    for raw_token in raw_query.split():
        cleaned = raw_token.replace('"', "").replace("\x00", "").strip()
        if cleaned and _WORD_CHAR_RE.search(cleaned):
            tokens.append(f'"{cleaned}"')
    return " ".join(tokens)


class PublishedPostQuerySet(models.QuerySet):
    """QuerySet helpers scoped strictly to published, non-future posts."""

    def on_this_day(self, month_day: str) -> PublishedPostQuerySet:
        """Filter posts by MM-DD using the indexed stored generated column."""
        return self.filter(published_month_day=month_day)

    def search(self, raw_query: str) -> PublishedPostQuerySet:
        """Search Post_Search with sanitized FTS5 tokens and filter through published posts."""
        fts_query = sanitize_fts5_query(raw_query)
        if not fts_query:
            return self.none()

        with connections[self.db].cursor() as cursor:
            cursor.execute(
                "SELECT rowid, bm25(Post_Search, 5.0, 2.0, 1.0) AS score "
                "FROM Post_Search "
                "WHERE Post_Search MATCH %s "
                "ORDER BY score ASC, rowid DESC;",
                [fts_query],
            )
            matched_ids = [row[0] for row in cursor.fetchall()]

        if not matched_ids:
            return self.none()

        rank_order = models.Case(
            *[models.When(pk=pk, then=models.Value(idx)) for idx, pk in enumerate(matched_ids)],
            output_field=models.IntegerField(),
        )
        return self.filter(pk__in=matched_ids).order_by(rank_order)


class PublishedPostManager(models.Manager):
    """Default-safe manager for all public read paths; excludes drafts and scheduled posts."""

    def get_queryset(self) -> PublishedPostQuerySet:
        # Use Value(False) so Django compiles `is_draft = 0` rather than `NOT is_draft`,
        # enabling SQLite's query planner to use composite indexes led by `is_draft`.
        return PublishedPostQuerySet(self.model, using=self._db).filter(
            is_draft=models.Value(False),
            published_at__lte=timezone.now(),
        )

    def on_this_day(self, month_day: str) -> PublishedPostQuerySet:
        """Return published posts matching the MM-DD stored generated column index."""
        return self.get_queryset().on_this_day(month_day)

    def search(self, raw_query: str) -> PublishedPostQuerySet:
        """Return BM25-ranked published posts matching a sanitized FTS5 query."""
        return self.get_queryset().search(raw_query)
