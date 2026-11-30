"""Parser tests for the RSS collector (echowatch.collectors.rss).

urlopen is stubbed with fixture feeds — no network. Run with pytest,
or directly:

    python3 tests/test_rss.py
"""

import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.collectors.rss import RSSCollector

RSS_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<title>Example News</title>
<item>
  <title>AI agents join the night shift</title>
  <link>https://example.com/a1</link>
  <guid>https://example.com/a1</guid>
  <description>Factories deploy &lt;b&gt;agents&lt;/b&gt; after hours.</description>
  <pubDate>Tue, 13 Oct 2026 20:15:00 GMT</pubDate>
</item>
<item>
  <title>Local bakery wins award</title>
  <link>https://example.com/a2</link>
  <guid>https://example.com/a2</guid>
  <description>Sourdough takes the prize.</description>
  <pubDate>Tue, 13 Oct 2026 18:00:00 GMT</pubDate>
</item>
</channel></rss>
"""

ATOM_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<title>Example Atom</title>
<entry>
  <title>Agents all the way down</title>
  <link href="https://example.org/e1" />
  <id>urn:example:e1</id>
  <summary>On autonomous agents and their agents.</summary>
  <published>2026-10-13T10:00:00Z</published>
  <author><name>Jane Doe</name></author>
</entry>
</feed>
"""

FEEDS = {
    "https://example.com/rss.xml": RSS_XML,
    "https://example.org/atom.xml": ATOM_XML,
}


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _stub_urlopen(monkeypatch_target):
    def fake_urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else req
        return _FakeResponse(FEEDS[url])

    monkeypatch_target.urlopen = fake_urlopen


def test_rss_fetch_parses_and_filters():
    original = urllib.request.urlopen
    _stub_urlopen(urllib.request)
    try:
        collector = RSSCollector(feed_urls=list(FEEDS))
        all_items = collector.fetch("")
        assert len(all_items) == 3, f"expected 3 items, got {len(all_items)}"
        assert all(i.source == "rss" for i in all_items)

        hits = collector.fetch("agents")
        titles = {i.title for i in hits}
        assert titles == {"AI agents join the night shift", "Agents all the way down"}

        first = next(i for i in all_items if i.external_id == "https://example.com/a1")
        assert first.author == ""  # fixture has no author element
        assert "agents" in first.text and "<b>" not in first.text
        assert first.published_at is not None and first.published_at.year == 2026

        atom = next(i for i in all_items if i.url == "https://example.org/e1")
        # Shared-parser semantics: Atom entries carry no <guid>, so the
        # external id falls back to the entry URL (same as config sources).
        assert atom.external_id == "https://example.org/e1"
        assert atom.title == "Agents all the way down"
    finally:
        urllib.request.urlopen = original


def test_rss_no_feeds_returns_empty():
    assert RSSCollector(feed_urls=[]).fetch("anything") == []


if __name__ == "__main__":
    test_rss_fetch_parses_and_filters()
    test_rss_no_feeds_returns_empty()
    print("test_rss: 2/2 PASS")
