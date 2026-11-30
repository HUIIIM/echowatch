"""Reddit collector via the public search RSS/Atom export (no key).

Measured key-free channel status, 2026-10-13 (this network):
  - https://www.reddit.com/search.json  -> HTTP 403. Reddit serves an
    HTML block page to unauthenticated JSON requests; the old
    "just append .json" channel is closed without OAuth.
  - https://www.reddit.com/search.rss   -> HTTP 200, Atom feed.
    This is the channel this collector uses.

The Atom feed mixes subreddit entries (id t5_*) with post entries
(id t3_*); only posts are kept. Post bodies arrive as escaped HTML in
<content> and are cleaned to plain text by the shared feed parser.
If Reddit ever closes the RSS export too, the fallback is the official
API with OAuth app credentials — deliberately not implemented here;
this project does not register apps or hold user credentials for it.
"""

from __future__ import annotations

import urllib.parse
import urllib.request
from datetime import datetime

from ..config import DEFAULT_USER_AGENT
from ..models import Item
from .base import BaseCollector
from .from_config import SourceConfig, _parse_feed

SEARCH_BASE = "https://www.reddit.com/search.rss"

_CFG = SourceConfig(
    name="reddit",
    type="rss",
    url_template="",
    fields={
        "id": "id",
        "title": "title",
        "url": "link",
        "author": "author",
        "text": "content",
        "published": "updated",
    },
)


def parse_search_feed(raw: bytes) -> list[Item]:
    """Normalize a reddit search Atom feed into post Items (pure)."""
    items: list[Item] = []
    for item in _parse_feed(raw, _CFG):
        if not item.external_id.startswith("t3_"):
            continue  # subreddit / community entries are not mentions
        if item.author.startswith("/u/"):
            item.author = item.author[3:]
        items.append(item)
    return items


class RedditCollector(BaseCollector):
    source_id = "reddit"

    def __init__(self, limit: int = 25, timeout: int = 30, sort: str = "new") -> None:
        self.limit = limit
        self.timeout = timeout
        self.sort = sort

    def fetch(self, keyword: str, since: datetime | None = None) -> list[Item]:
        params = {"q": keyword, "sort": self.sort, "limit": str(self.limit)}
        url = SEARCH_BASE + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_USER_AGENT})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            raw = resp.read()
        items = parse_search_feed(raw)
        if since is not None:
            items = [
                i
                for i in items
                if i.published_at is None or i.published_at >= since
            ]
        return items
