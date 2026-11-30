"""CSV import: bring mentions exported from another tool.

Columns are recognized by name, case-insensitively, so exports from
Brandwatch, Meltwater, Talkwalker, Brand24, Google Sheets or EchoWatch's
own CSV load without a template:

    title     title | headline | snippet | full text (first line)
    url       url | link | permalink | original url
    text      text | content | body | full text | snippet | description
    author    author | author name | username | screen name | source name
    published published_at | date | published | created_at | publish date | time
    source    source | site | domain | platform  (else the --source name)
    id        item_key | id | mention id | guid  (else the URL)

A row needs a URL or a title; anything else is optional. Imported rows go
through the same dedupe as collected ones (re-importing adds nothing) and
are tagged `raw.imported_from` so they can always be told apart.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any

from .collectors.from_config import _parse_datetime as _parse_published
from .dedupe import hash_dedupe
from .models import Item
from .store import Store

ALIASES = {
    "title": ["title", "headline", "snippet"],
    "url": ["url", "link", "permalink", "original url", "original_url"],
    "text": ["text", "content", "body", "full text", "full_text", "snippet", "description"],
    "author": ["author", "author name", "author_name", "username", "screen name", "screen_name", "source name"],
    "published": ["published_at", "date", "published", "created_at", "publish date", "time", "datetime"],
    "source": ["source", "site", "domain", "platform"],
    "id": ["item_key", "id", "mention id", "mention_id", "guid"],
}

MAX_ROWS = 200_000


def _column_map(header: list[str]) -> dict[str, str]:
    lower = {h.strip().lower(): h for h in header}
    mapping = {}
    for field, names in ALIASES.items():
        for n in names:
            if n in lower:
                mapping[field] = lower[n]
                break
    return mapping


def parse_csv(text: str, default_source: str = "import", label: str = "csv") -> tuple[list[Item], dict]:
    """Parse CSV text into Items. Returns (items, report)."""
    text = text.lstrip("﻿")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    header = list(reader.fieldnames or [])
    cols = _column_map(header)
    report: dict[str, Any] = {"columns": cols, "rows": 0, "skipped": 0,
                              "unmapped": [h for h in header if h not in cols.values()]}
    if "url" not in cols and "title" not in cols:
        raise ValueError("CSV needs a url/link column or a title/headline column")
    items: list[Item] = []
    for n, row in enumerate(reader):
        if n >= MAX_ROWS:
            raise ValueError(f"more than {MAX_ROWS:,} rows; split the file")
        report["rows"] += 1

        def get(field: str, row=row) -> str:
            col = cols.get(field)
            return (row.get(col) or "").strip() if col else ""

        url, title = get("url"), get("title")
        if not url and not title:
            report["skipped"] += 1
            continue
        text_val = get("text")
        if not title:
            title = text_val.splitlines()[0][:200] if text_val else ""
        source = get("source") or default_source
        ext_id = get("id")
        if ext_id.startswith(source + ":"):
            ext_id = ext_id[len(source) + 1:]
        items.append(Item(
            source=source[:60], external_id=ext_id or url or title[:120], title=title, url=url,
            author=get("author"), text=text_val, published_at=_parse_published(get("published")),
            raw={"imported_from": label, "imported_at": datetime.now(timezone.utc).isoformat()},
        ))
    return items, report


def import_csv(db_path: str, text: str, default_source: str = "import", label: str = "csv") -> dict:
    items, report = parse_csv(text, default_source, label)
    unique = hash_dedupe(items)
    store = Store(db_path)
    try:
        inserted, skipped = store.insert_many(unique)
    finally:
        store.close()
    report.update(parsed=len(items), inserted=inserted, duplicates=skipped + (len(items) - len(unique)))
    return report
