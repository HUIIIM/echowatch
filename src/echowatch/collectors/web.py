"""Generic web-page collector: seed-URL driven, optional JS rendering.

This is the fallback collector for sources that have no API and no feed:
blog posts, news pages, announcement pages. It is NOT used by the API
collectors (HN/RSS/GDELT/...) - those never touch a browser.

Rendering switch (matrix row C5):
- ``use_render=False`` (default): plain HTTP fetch + article extraction.
  Fast; right for server-rendered pages.
- ``use_render=True``: the page is first rendered in headless Chromium
  (echowatch.render) and the post-JavaScript DOM is extracted. Required
  for pages whose text is injected by JavaScript - fetching those raw
  yields an empty app shell. Rendering is roughly 100x slower than a raw
  fetch, so it is opt-in per collector instance: enable it only for seed
  lists known to need it.

Semantics of fetch(keyword, since):
- keyword: case-insensitive substring filter over title+text; "" (or
  None) disables filtering, which is the normal mode for seed pages -
  the subscription is the seed list itself.
- since: accepted for interface compatibility and ignored. Seed pages
  carry no trustworthy publish time at this layer; downstream dedupe
  (content hash in the store) is what makes re-runs cheap and safe.

Failure handling: a seed that fails to fetch/render is skipped and the
remaining seeds still run; if EVERY seed fails, the first error is
re-raised so a broken source is loud instead of silently empty.
"""

from __future__ import annotations

import hashlib
import urllib.request
from datetime import datetime

from .. import netguard
from ..config import DEFAULT_USER_AGENT
from ..dedupe import canonical_url
from ..extract import extract_article
from ..models import Item
from ..render import fetch_rendered
from .base import BaseCollector


class WebCollector(BaseCollector):
    source_id = "web"

    def __init__(
        self,
        seed_urls: list[str] | None = None,
        use_render: bool = False,
        timeout: int = 30,
        render_settle_ms: int = 0,
    ) -> None:
        self.seed_urls = list(seed_urls or [])
        self.use_render = use_render
        self.timeout = timeout
        self.render_settle_ms = render_settle_ms

    def _fetch_html(self, url: str) -> str:
        if self.use_render:
            return fetch_rendered(
                url, timeout=self.timeout, settle_ms=self.render_settle_ms
            )
        req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_USER_AGENT})
        with netguard.urlopen(req, timeout=self.timeout) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.read().decode(charset, errors="replace")

    def fetch(self, keyword: str, since: datetime | None = None) -> list[Item]:
        items: list[Item] = []
        errors: list[Exception] = []
        for url in self.seed_urls:
            try:
                html = self._fetch_html(url)
            except Exception as exc:  # per-seed isolation; see module docstring
                errors.append(exc)
                continue
            title, text = extract_article(html)
            if not text:
                # An app shell (JS page fetched without rendering) or a
                # page with no article body: nothing to listen to.
                continue
            if keyword and keyword.lower() not in (title + "\n" + text).lower():
                continue
            external_id = hashlib.sha256(
                canonical_url(url).encode("utf-8")
            ).hexdigest()[:16]
            items.append(
                Item(
                    source=self.source_id,
                    external_id=external_id,
                    title=title or url,
                    url=url,
                    text=text,
                    raw={
                        "fetch": "rendered" if self.use_render else "raw",
                        "html_chars": len(html),
                        "seed_url": url,
                    },
                )
            )
        if not items and errors and len(errors) == len(self.seed_urls):
            raise errors[0]
        return items
