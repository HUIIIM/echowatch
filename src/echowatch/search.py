"""Full-text search over stored mentions (SQLite FTS5).

Why FTS5: it ships inside SQLite itself, so search needs no extra
service (no Elasticsearch) and the index lives in the same database
file as `items` (see store.py). That keeps EchoWatch's core promise:
single host, zero required dependencies.

Design: the FTS table is standalone (not external-content). Rows are
keyed by `item_key` = "<source>:<external_id>", the natural identity
of an Item (see models.py). Index an Item after storing it; query with
search(). Re-indexing the same item_key replaces the old row, so
re-runs are idempotent.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .models import Item

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
    item_key UNINDEXED,
    title,
    text
);
"""


@dataclass
class SearchHit:
    item_key: str  # "<source>:<external_id>"
    title: str
    snippet: str  # matched excerpt from the body, [bracketed] terms
    rank: float  # FTS5 bm25 rank; lower is a better match


def item_key(source: str, external_id: str) -> str:
    return f"{source}:{external_id}"


def connect(db_path: str) -> sqlite3.Connection:
    """Open the search database (same file as the store) and ensure the FTS table."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    ensure_schema(conn)
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(FTS_SCHEMA)
    conn.commit()


def index_item(conn: sqlite3.Connection, item: Item) -> None:
    """Index one item's title/body. Re-indexing replaces the prior row."""
    key = item_key(item.source, item.external_id)
    conn.execute("DELETE FROM items_fts WHERE item_key = ?", (key,))
    conn.execute(
        "INSERT INTO items_fts (item_key, title, text) VALUES (?, ?, ?)",
        (key, item.title, item.text),
    )
    conn.commit()


def index_items(conn: sqlite3.Connection, items: list[Item]) -> int:
    """Index many items; returns how many were indexed."""
    for item in items:
        index_item(conn, item)
    return len(items)


def _to_match_query(query: str) -> str:
    """Turn free text into a safe FTS5 MATCH expression (terms ANDed).

    Each whitespace-separated term is double-quoted, so user input can
    never break out into FTS5 operators.
    """
    terms = [t.replace('"', '""') for t in query.split() if t.strip()]
    return " AND ".join(f'"{t}"' for t in terms)


def search(conn: sqlite3.Connection, query: str, limit: int = 20) -> list[SearchHit]:
    """Full-text search over indexed titles/bodies, best match first."""
    match = _to_match_query(query)
    if not match:
        return []
    rows = conn.execute(
        """
        SELECT item_key, title,
               snippet(items_fts, 2, '[', ']', ' ... ', 12) AS snip,
               bm25(items_fts) AS rank
        FROM items_fts
        WHERE items_fts MATCH ?
        ORDER BY rank
        LIMIT ?
        """,
        (match, limit),
    ).fetchall()
    return [
        SearchHit(item_key=r[0], title=r[1], snippet=r[2], rank=float(r[3]))
        for r in rows
    ]


def search_db(db_path: str, query: str, limit: int = 20) -> list[SearchHit]:
    """Minimal runnable entry point: open db, search, close."""
    conn = connect(db_path)
    try:
        return search(conn, query, limit=limit)
    finally:
        conn.close()
