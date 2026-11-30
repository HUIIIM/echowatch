"""SQLite storage for collected mentions.

One table, `items`. Uniqueness is enforced on the dedupe content hash, so
re-running a collector never double-stores a mention. An author posting
the same text again (a feed bot re-sharing its own link every few hours:
each post has its own URL, so the hash differs) is a repeat, not a new
mention, and is skipped too - see is_repeat().
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .dedupe import content_hash, normalize_text
from .models import Item

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    content_hash TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    raw_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_items_source ON items(source);
CREATE INDEX IF NOT EXISTS idx_items_published ON items(published_at);
CREATE INDEX IF NOT EXISTS idx_items_author ON items(source, author);
"""


#: Shorter normalized texts are never treated as an author's repeat.
REPEAT_MIN_CHARS = 20


def repeat_text(title: str, text: str) -> str:
    """What an author's repeat is judged on: the title, or the body when there is none.

    Bluesky posts and Reddit self-posts arrive with an empty title (the
    dashboard shows their text instead, views.display_title), so a
    title-only check would wave every one of them through.
    """
    return normalize_text(title if (title or "").strip() else text)


class Store:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path, timeout=15.0)
        self.conn.row_factory = sqlite3.Row
        try:
            self.conn.execute("PRAGMA journal_mode=WAL")  # readers never block the collector's writes
            self.conn.execute("PRAGMA synchronous=NORMAL")
        except sqlite3.DatabaseError:  # read-only mount: the default journal still works
            pass
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def is_repeat(self, item: Item) -> bool:
        """True when this author already has a stored post with the same text.

        Same source, same author, same normalized post text (repeat_text:
        the title, or the body for title-less sources like Bluesky). Texts
        under REPEAT_MIN_CHARS are exempt: one person can say "thanks!" twice.
        """
        if not item.author:
            return False
        norm = repeat_text(item.title, item.text)
        if len(norm) < REPEAT_MIN_CHARS:
            return False
        rows = self.conn.execute(
            "SELECT title, text FROM items WHERE source = ? AND author = ?", (item.source, item.author))
        return any(repeat_text(r[0], r[1]) == norm for r in rows)

    def insert(self, item: Item) -> bool:
        """Insert one item. Returns False if it was a duplicate or an author's repeat."""
        if self.is_repeat(item):
            return False
        cur = self.conn.execute(
            """
            INSERT OR IGNORE INTO items
                (source, external_id, content_hash, title, url, author, text,
                 published_at, fetched_at, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item.source,
                item.external_id,
                content_hash(item),
                item.title,
                item.url,
                item.author,
                item.text,
                item.published_at.isoformat() if item.published_at else None,
                datetime.now(timezone.utc).isoformat(),
                json.dumps(item.raw, ensure_ascii=False),
            ),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def insert_many(self, items: list[Item]) -> tuple[int, int]:
        """Insert many; returns (inserted, skipped_duplicates)."""
        inserted = sum(1 for item in items if self.insert(item))
        return inserted, len(items) - inserted

    def fetch_all(self, source: str | None = None) -> list[Item]:
        sql = "SELECT * FROM items"
        args: tuple = ()
        if source:
            sql += " WHERE source = ?"
            args = (source,)
        sql += " ORDER BY published_at DESC"
        rows = self.conn.execute(sql, args).fetchall()
        return [self._row_to_item(r) for r in rows]

    def count(self, source: str | None = None) -> int:
        if source:
            row = self.conn.execute(
                "SELECT COUNT(*) AS c FROM items WHERE source = ?", (source,)
            ).fetchone()
        else:
            row = self.conn.execute("SELECT COUNT(*) AS c FROM items").fetchone()
        return int(row["c"])

    def source_stats(self) -> list[dict]:
        """Per-source collection health: total rows and last fetch time.

        `last_fetched_at` is when EchoWatch last *stored* a row from the
        source (fetched_at), not when the mention was published - the
        dashboard's data-health zone needs collector liveness.
        """
        rows = self.conn.execute(
            "SELECT source, COUNT(*) AS n, MAX(fetched_at) AS last "
            "FROM items GROUP BY source ORDER BY n DESC, source"
        ).fetchall()
        return [
            {
                "source": r["source"],
                "total": int(r["n"]),
                "last_fetched_at": datetime.fromisoformat(r["last"]) if r["last"] else None,
            }
            for r in rows
        ]

    def close(self) -> None:
        self.conn.close()

    @staticmethod
    def _row_to_item(row: sqlite3.Row) -> Item:
        published = row["published_at"]
        return Item(
            source=row["source"],
            external_id=row["external_id"],
            title=row["title"],
            url=row["url"],
            author=row["author"],
            text=row["text"],
            published_at=datetime.fromisoformat(published) if published else None,
            raw=json.loads(row["raw_json"] or "{}"),
        )
