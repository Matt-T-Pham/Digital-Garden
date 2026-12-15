"""Custom ORM managers and querysets enforcing default-safe draft isolation."""

from __future__ import annotations

from django.db import models
from django.utils import timezone


class PublishedPostQuerySet(models.QuerySet):
    """QuerySet helpers scoped strictly to published, non-future posts."""

    def on_this_day(self, month_day: str) -> PublishedPostQuerySet:
        """Filter posts by MM-DD using the indexed stored generated column."""
        return self.filter(published_month_day=month_day)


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
