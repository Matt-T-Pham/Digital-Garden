"""Migration adding Post/PostMedia CheckConstraints and tightening FTS5 trigger guards."""

from django.db import migrations, models

UPDATE_FTS5_TRIGGERS_SQL = """
DROP TRIGGER IF EXISTS post_au;
DROP TRIGGER IF EXISTS post_ad;
DROP TRIGGER IF EXISTS post_ai;

CREATE TRIGGER post_ai AFTER INSERT ON Post
WHEN new.is_draft = 0 AND new.published_at IS NOT NULL BEGIN
    INSERT INTO Post_Search(rowid, title, excerpt, content_markdown)
    VALUES (new.id, new.title, new.excerpt, new.content_markdown);
END;

CREATE TRIGGER post_ad AFTER DELETE ON Post
WHEN old.is_draft = 0 AND old.published_at IS NOT NULL BEGIN
    INSERT INTO Post_Search(Post_Search, rowid, title, excerpt, content_markdown)
    VALUES ('delete', old.id, old.title, old.excerpt, old.content_markdown);
END;

CREATE TRIGGER post_au AFTER UPDATE ON Post BEGIN
    INSERT INTO Post_Search(Post_Search, rowid, title, excerpt, content_markdown)
    SELECT 'delete', old.id, old.title, old.excerpt, old.content_markdown
    WHERE old.is_draft = 0 AND old.published_at IS NOT NULL;
    INSERT INTO Post_Search(rowid, title, excerpt, content_markdown)
    SELECT new.id, new.title, new.excerpt, new.content_markdown
    WHERE new.is_draft = 0 AND new.published_at IS NOT NULL;
END;

INSERT INTO Post_Search(Post_Search) VALUES ('delete-all');
INSERT INTO Post_Search(rowid, title, excerpt, content_markdown)
SELECT id, title, excerpt, content_markdown
FROM Post
WHERE is_draft = 0 AND published_at IS NOT NULL;
"""

RESTORE_0002_TRIGGERS_SQL = """
DROP TRIGGER IF EXISTS post_au;
DROP TRIGGER IF EXISTS post_ad;
DROP TRIGGER IF EXISTS post_ai;

CREATE TRIGGER post_ai AFTER INSERT ON Post WHEN new.is_draft = 0 BEGIN
    INSERT INTO Post_Search(rowid, title, excerpt, content_markdown)
    VALUES (new.id, new.title, new.excerpt, new.content_markdown);
END;

CREATE TRIGGER post_ad AFTER DELETE ON Post WHEN old.is_draft = 0 BEGIN
    INSERT INTO Post_Search(Post_Search, rowid, title, excerpt, content_markdown)
    VALUES ('delete', old.id, old.title, old.excerpt, old.content_markdown);
END;

CREATE TRIGGER post_au AFTER UPDATE ON Post BEGIN
    INSERT INTO Post_Search(Post_Search, rowid, title, excerpt, content_markdown)
    SELECT 'delete', old.id, old.title, old.excerpt, old.content_markdown WHERE old.is_draft = 0;
    INSERT INTO Post_Search(rowid, title, excerpt, content_markdown)
    SELECT new.id, new.title, new.excerpt, new.content_markdown WHERE new.is_draft = 0;
END;

INSERT INTO Post_Search(Post_Search) VALUES ('delete-all');
INSERT INTO Post_Search(rowid, title, excerpt, content_markdown)
SELECT id, title, excerpt, content_markdown FROM Post WHERE is_draft = 0;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("content", "0002_fts5_search"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="post",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("is_draft", True),
                    models.Q(
                        ("published_at__isnull", False),
                        ("published_local_date__isnull", False),
                    ),
                    _connector="OR",
                ),
                name="chk_post_published_dates_required",
            ),
        ),
        migrations.AddConstraint(
            model_name="postmedia",
            constraint=models.CheckConstraint(
                condition=models.Q(("height__gt", 0), ("width__gt", 0)),
                name="chk_post_media_positive_dimensions",
            ),
        ),
        migrations.RunSQL(
            sql=UPDATE_FTS5_TRIGGERS_SQL,
            reverse_sql=RESTORE_0002_TRIGGERS_SQL,
        ),
    ]
