"""Bluesky collector via the AT Protocol AppView search (no key).

Measured key-free channel status, 2026-10-13 (this network):
  - https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts
        -> HTTP 403 (block page). The public AppView host is not
           reachable from here.
  - https://api.bsky.app/xrpc/app.bsky.feed.searchPosts
        -> HTTP 200, unauthenticated. This is the endpoint used.

No account, app password, or OAuth is involved. If Bluesky gates
search behind auth later, fetch() will surface the 401/403 as-is;
this project does not register accounts for it.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime

from ..config import DEFAULT_USER_AGENT
from ..models import Item
from .base import BaseCollector
from .from_config import _parse_datetime

API_BASE = "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts"


def parse_posts(payload: dict) -> list[Item]:
    """Normalize a searchPosts payload into Items (pure; unit-tested)."""
    items: list[Item] = []
    for post in payload.get("posts", []):
        uri = post.get("uri") or ""
        record = post.get("record") or {}
        author = post.get("author") or {}
        handle = author.get("handle") or ""
        rkey = uri.rsplit("/", 1)[-1] if uri else ""
        url = (
            f"https://bsky.app/profile/{handle}/post/{rkey}"
            if handle and rkey
            else ""
        )
        items.append(
            Item(
                source="bluesky",
                external_id=uri or post.get("cid") or "",
                title="",
                url=url,
                author=handle,
                text=record.get("text") or "",
                published_at=_parse_datetime(record.get("createdAt")),
                raw=post,
            )
        )
    return items


class BlueskyCollector(BaseCollector):
    source_id = "bluesky"

    def __init__(self, limit: int = 25, timeout: int = 30, sort: str = "latest") -> None:
        self.limit = limit
        self.timeout = timeout
        self.sort = sort

    def fetch(self, keyword: str, since: datetime | None = None) -> list[Item]:
        params = {"q": keyword, "limit": str(self.limit), "sort": self.sort}
        if since is not None:
            params["since"] = since.astimezone().isoformat()
        url = API_BASE + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_USER_AGENT})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        items = parse_posts(payload)
        if since is not None:
            items = [
                i
                for i in items
                if i.published_at is None or i.published_at >= since
            ]
        return items
