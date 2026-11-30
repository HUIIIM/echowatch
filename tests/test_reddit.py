"""Parser tests for the Reddit collector (echowatch.collectors.reddit).

Fixture Atom feed in the exact shape www.reddit.com/search.rss
returns — no network. Run with pytest, or directly:

    python3 tests/test_reddit.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.collectors.reddit import parse_search_feed

FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<updated>2026-10-14T03:44:49+00:00</updated>
<entry>
  <author><name>/u/mcr55</name><uri>https://www.reddit.com/user/mcr55</uri></author>
  <content type="html">&lt;div&gt; The high-signal hub for artificial intelligence! &lt;/div&gt;</content>
  <id>t5_3crzr</id>
  <link href="https://www.reddit.com/r/ArtificialInteligence/" />
  <updated>2016-02-25T04:10:14+00:00</updated>
  <title>Artificial Intelligence</title>
</entry>
<entry>
  <author><name>/u/someposter</name><uri>https://www.reddit.com/user/someposter</uri></author>
  <content type="html">&lt;div&gt; I built an &lt;b&gt;AI agent&lt;/b&gt; that triages my inbox. &lt;/div&gt; &lt;div&gt; &lt;a href="https://www.reddit.com/r/artificial/comments/abc123/i_built_an_ai_agent/"&gt;[link]&lt;/a&gt; &lt;/div&gt;</content>
  <id>t3_abc123</id>
  <link href="https://www.reddit.com/r/artificial/comments/abc123/i_built_an_ai_agent/" />
  <updated>2026-10-14T03:30:00+00:00</updated>
  <title>I built an AI agent</title>
</entry>
<entry>
  <author><name>/u/other</name><uri>https://www.reddit.com/user/other</uri></author>
  <content type="html">&lt;div&gt; Second post body &lt;/div&gt;</content>
  <id>t3_def456</id>
  <link href="https://www.reddit.com/r/MachineLearning/comments/def456/second_post/" />
  <updated>2026-10-14T02:00:00+00:00</updated>
  <title>Second post</title>
</entry>
</feed>
"""


def test_parse_search_feed_keeps_only_posts():
    items = parse_search_feed(FEED)
    assert len(items) == 2, f"expected 2 posts (t5_ filtered), got {len(items)}"
    first = items[0]
    assert first.source == "reddit"
    assert first.external_id == "t3_abc123"
    assert first.title == "I built an AI agent"
    assert first.author == "someposter"  # "/u/" prefix stripped
    assert first.url.endswith("/comments/abc123/i_built_an_ai_agent/")
    assert "AI agent" in first.text and "<b>" not in first.text
    assert "[link]" in first.text  # anchor text survives HTML cleaning
    assert first.published_at is not None
    assert first.published_at.year == 2026 and first.published_at.hour == 3


def test_parse_search_feed_empty():
    empty = b'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>'
    assert parse_search_feed(empty) == []


if __name__ == "__main__":
    test_parse_search_feed_keeps_only_posts()
    test_parse_search_feed_empty()
    print("test_reddit: 2/2 PASS")
