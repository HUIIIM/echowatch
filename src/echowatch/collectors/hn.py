"""Hacker News collector via the Algolia search API (no key required).

API docs: https://hn.algolia.com/api
Endpoint used: GET /api/v1/search?query=...&tags=story
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from ..config import DEFAULT_USER_AGENT
from ..models import Item
from .base import BaseCollector

API_BASE = "https://hn.algolia.com/api/v1/search"


class HNCollector(BaseCollector):
    source_id = "hn"

    def __init__(self, hits_per_page: int = 50, timeout: int = 30) -> None:
        self.hits_per_page = hits_per_page
        self.timeout = timeout

    def fetch(self, keyword: str, since: datetime | None = None) -> list[Item]:
        params = {
            "query": keyword,
            "tags": "story",
            "hitsPerPage": str(self.hits_per_page),
        }
        if since is not None:
            params["numericFilters"] = f"created_at_i>{int(since.timestamp())}"
        url = API_BASE + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_USER_AGENT})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))

        items: list[Item] = []
        for hit in payload.get("hits", []):
            object_id = hit.get("objectID", "")
            title = hit.get("title") or hit.get("story_title") or ""
            link = hit.get("url") or f"https://news.ycombinator.com/item?id={object_id}"
            created = hit.get("created_at_i")
            published = (
                datetime.fromtimestamp(created, tz=timezone.utc) if created else None
            )
            items.append(
                Item(
                    source=self.source_id,
                    external_id=str(object_id),
                    title=title,
                    url=link,
                    author=hit.get("author", "") or "",
                    text=hit.get("story_text") or "",
                    published_at=published,
                    raw=hit,
                )
            )
        return items
