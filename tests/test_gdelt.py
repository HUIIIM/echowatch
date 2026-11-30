"""Parser tests for the GDELT collector (echowatch.collectors.gdelt).

Fixture payload only — no network. Run with pytest, or directly:

    python3 tests/test_gdelt.py
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.collectors.gdelt import parse_articles, parse_seendate

PAYLOAD = {
    "articles": [
        {
            "url": "https://example.com/news/ai-plant",
            "url_mobile": "",
            "title": "AI plant opens in Ohio",
            "seendate": "20261013T234501Z",
            "domain": "example.com",
            "language": "English",
            "sourcecountry": "United States",
        },
        {
            "url": "https://other.example.org/story/robots",
            "title": "Robots learn to fold laundry",
            "seendate": "20261013T120000Z",
            "domain": "other.example.org",
        },
        {"title": "missing url is skipped", "seendate": "20261013T120000Z"},
    ]
}


def test_parse_articles_maps_fields():
    items = parse_articles(PAYLOAD)
    assert len(items) == 2, f"expected 2 items, got {len(items)}"
    first = items[0]
    assert first.source == "gdelt"
    assert first.external_id == "https://example.com/news/ai-plant"
    assert first.url == first.external_id
    assert first.title == "AI plant opens in Ohio"
    assert first.author == "example.com"
    assert first.text == first.title  # DOC API has no body; headline fallback
    assert first.published_at == datetime(2026, 10, 13, 23, 45, 1, tzinfo=timezone.utc)
    assert first.raw["domain"] == "example.com"


def test_parse_seendate():
    assert parse_seendate("20260101T000000Z") == datetime(
        2026, 1, 1, tzinfo=timezone.utc
    )
    assert parse_seendate("not-a-date") is None
    assert parse_seendate("") is None
    assert parse_seendate(None) is None


def test_parse_articles_empty():
    assert parse_articles({}) == []
    assert parse_articles({"articles": []}) == []


if __name__ == "__main__":
    test_parse_articles_maps_fields()
    test_parse_seendate()
    test_parse_articles_empty()
    print("test_gdelt: 3/3 PASS")
