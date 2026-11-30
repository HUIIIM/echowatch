"""Parser tests for the Bluesky collector (echowatch.collectors.bluesky).

Fixture searchPosts payload only — no network. Run with pytest, or
directly:

    python3 tests/test_bluesky.py
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.collectors.bluesky import parse_posts

PAYLOAD = {
    "posts": [
        {
            "uri": "at://did:plc:aaa/app.bsky.feed.post/3mxaaa",
            "cid": "bafyrei-aaa",
            "author": {"did": "did:plc:aaa", "handle": "alice.bsky.social",
                       "displayName": "Alice"},
            "record": {
                "text": "Shipping my AI agent today. It triages mentions.",
                "createdAt": "2026-10-14T03:12:00.000Z",
            },
            "indexedAt": "2026-10-14T03:12:05.000Z",
        },
        {
            "uri": "at://did:plc:bbb/app.bsky.feed.post/3mxbbb",
            "cid": "bafyrei-bbb",
            "author": {"did": "did:plc:bbb", "handle": "bob.example.com"},
            "record": {"text": "quiet day", "createdAt": "2026-10-14T01:00:00Z"},
            "indexedAt": "2026-10-14T01:00:01Z",
        },
    ],
    "cursor": "202610140300000000::bafyrei-ccc",
}


def test_parse_posts_maps_fields():
    items = parse_posts(PAYLOAD)
    assert len(items) == 2
    first = items[0]
    assert first.source == "bluesky"
    assert first.external_id == "at://did:plc:aaa/app.bsky.feed.post/3mxaaa"
    assert first.url == "https://bsky.app/profile/alice.bsky.social/post/3mxaaa"
    assert first.author == "alice.bsky.social"
    assert first.text.startswith("Shipping my AI agent")
    assert first.published_at == datetime(2026, 10, 14, 3, 12, tzinfo=timezone.utc)
    assert first.raw["cid"] == "bafyrei-aaa"


def test_parse_posts_empty():
    assert parse_posts({}) == []
    assert parse_posts({"posts": []}) == []


if __name__ == "__main__":
    test_parse_posts_maps_fields()
    test_parse_posts_empty()
    print("test_bluesky: 2/2 PASS")
