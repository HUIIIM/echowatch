"""GDELT collector via the DOC 2.0 API (no key required).

API: GET https://api.gdeltproject.org/api/v2/doc/doc?mode=artlist
GDELT indexes news coverage across global media. The DOC API returns
headlines + outlet domain (no article body), so `text` falls back to
the headline and `author` carries the publishing domain — the same
mapping the config template in configs/templates/gdelt.toml uses.

Rate limit: GDELT asks for at most one request every 5 seconds per IP
and answers HTTP 429 past that. fetch() retries a 429 twice with a
6-second pause before giving up. Note the limit is per egress IP: on a
shared/NATed egress the budget may already be spent by others (seen
2026-10-13: the default sandbox egress got persistent 429s while a
second egress IP went through immediately).
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from ..config import DEFAULT_USER_AGENT
from ..models import Item
from .base import BaseCollector

API_BASE = "https://api.gdeltproject.org/api/v2/doc/doc"
_RETRY_PAUSE_SECONDS = 6
_MAX_ATTEMPTS = 3


def parse_seendate(value: str | None) -> datetime | None:
    """GDELT timestamps look like 20261013T234501Z (UTC)."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def parse_articles(payload: dict) -> list[Item]:
    """Normalize a DOC artlist payload into Items (pure; unit-tested)."""
    items: list[Item] = []
    for art in payload.get("articles", []):
        url = art.get("url") or ""
        # GDELT titles arrive with irregular whitespace; collapse it.
        title = " ".join((art.get("title") or "").split())
        if not url:
            continue
        items.append(
            Item(
                source="gdelt",
                external_id=url,
                title=title,
                url=url,
                author=art.get("domain") or "",
                text=title,
                published_at=parse_seendate(art.get("seendate")),
                raw=art,
            )
        )
    return items


class GDELTCollector(BaseCollector):
    source_id = "gdelt"

    def __init__(
        self,
        max_records: int = 75,
        timeout: int = 40,
        timespan: str = "30d",
    ) -> None:
        self.max_records = max_records
        self.timeout = timeout
        self.timespan = timespan

    def fetch(self, keyword: str, since: datetime | None = None) -> list[Item]:
        params = {
            "query": keyword,
            "mode": "artlist",
            "format": "json",
            "maxrecords": str(self.max_records),
            "sort": "DateDesc",
        }
        if since is not None:
            params["startdatetime"] = since.astimezone(timezone.utc).strftime(
                "%Y%m%d%H%M%S"
            )
        else:
            params["timespan"] = self.timespan
        url = API_BASE + "?" + urllib.parse.urlencode(params)
        payload = self._get_json(url)
        items = parse_articles(payload)
        if since is not None:
            items = [
                i
                for i in items
                if i.published_at is None or i.published_at >= since
            ]
        return items

    def _get_json(self, url: str) -> dict:
        last_error: Exception | None = None
        for attempt in range(_MAX_ATTEMPTS):
            try:
                req = urllib.request.Request(
                    url, headers={"User-Agent": DEFAULT_USER_AGENT}
                )
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                if exc.code != 429 or attempt == _MAX_ATTEMPTS - 1:
                    raise
                last_error = exc
                time.sleep(_RETRY_PAUSE_SECONDS)
        raise RuntimeError("GDELT request failed") from last_error
