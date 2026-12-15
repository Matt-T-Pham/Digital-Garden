"""Custom migration creating the Post_Search FTS5 virtual table and guarded sync triggers."""

from django.db import migrations

CREATE_FTS5_AND_TRIGGERS_SQL = """
CREATE VIRTUAL TABLE Post_Search USING fts5(
    title,
    excerpt,
    content_markdown,
    content='Post',
    content_rowid='id',
    tokenize='porter unicode61'
);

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

INSERT INTO Post_Search(rowid, title, excerpt, content_markdown)
SELECT id, title, excerpt, content_markdown FROM Post WHERE is_draft = 0;
"""

DROP_FTS5_AND_TRIGGERS_SQL = """
DROP TRIGGER IF EXISTS post_au;
DROP TRIGGER IF EXISTS post_ad;
DROP TRIGGER IF EXISTS post_ai;
DROP TABLE IF EXISTS Post_Search;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("content", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql=CREATE_FTS5_AND_TRIGGERS_SQL,
            reverse_sql=DROP_FTS5_AND_TRIGGERS_SQL,
        ),
    ]
