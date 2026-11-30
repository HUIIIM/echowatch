"""RSS/Atom feed collector (code source).

Polls a fixed list of feed URLs and matches items against the keyword
client-side (title+text, word boundary) — the same semantics config
sources use. The subscription list is a constructor argument:

    RSSCollector(feed_urls=["https://example.com/feed.xml"])

Instantiated with no arguments (what the CLI registry does) it falls
back to DEFAULT_FEEDS, two stable public feeds, so
`fetch --source rss` works out of the box.

Parsing reuses the validated feed parser from collectors.from_config
(RSS 2.0 / Atom, namespace-insensitive), driven by a SourceConfig with
the standard rss field defaults and source name "rss". Field naming
follows RSS 2.0 (guid/pubDate/description); Atom entries parse with
title/link/text intact, but an Atom-only author or <published> date
is not picked up unless the feed also uses the RSS names — both
DEFAULT_FEEDS are RSS 2.0, where everything maps.
"""

from __future__ import annotations

import urllib.request
from datetime import datetime

from .. import netguard
from ..config import DEFAULT_USER_AGENT
from ..models import Item
from .base import BaseCollector
from .from_config import SourceConfig, _keyword_match, _parse_feed

DEFAULT_FEEDS = [
    "https://hnrss.org/frontpage",
    "http://feeds.bbci.co.uk/news/world/rss.xml",
]


class RSSCollector(BaseCollector):
    source_id = "rss"

    def __init__(
        self,
        feed_urls: list[str] | None = None,
        timeout: int = 30,
    ) -> None:
        self.feed_urls = list(DEFAULT_FEEDS) if feed_urls is None else list(feed_urls)
        self.timeout = timeout
        self._cfg = SourceConfig(name="rss", type="rss", url_template="")

    def fetch(self, keyword: str, since: datetime | None = None) -> list[Item]:
        items: list[Item] = []
        for feed_url in self.feed_urls:
            req = urllib.request.Request(
                feed_url, headers={"User-Agent": DEFAULT_USER_AGENT}
            )
            with netguard.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
            items.extend(_parse_feed(raw, self._cfg))
        if keyword:
            items = [i for i in items if _keyword_match(keyword, i)]
        if since is not None:
            items = [
                i
                for i in items
                if i.published_at is None or i.published_at >= since
            ]
        return items
