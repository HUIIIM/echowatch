"""Tests for cross analysis (echowatch.analysis.cross).

Known-data assertions: a five-item store whose sentiment scores,
source-day cells, story spread and headline pairs are all computable
by hand (lexicon scores verified against analysis.sentiment):

    "Good news"       -> +0.4   (good x2 via title doubling: 2/(2+3))
    "Bad news"        -> -0.4
    "Good news today" -> +0.4
    "Good good day"   -> +4/7 = 0.5714

Run with pytest, or directly (no pytest needed):

    python3 tests/test_cross.py
"""

import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.analysis import cross
from echowatch.models import Item
from echowatch.store import Store

DAY1 = datetime(2026, 10, 12, 10, 0, tzinfo=timezone.utc)
DAY2 = datetime(2026, 10, 13, 9, 0, tzinfo=timezone.utc)


def _items() -> list[Item]:
    return [
        Item(source="hn", external_id="1", title="Good news",
             url="https://example.com/u1", published_at=DAY1),
        Item(source="hn", external_id="2", title="Bad news",
             url="https://example.com/u2", published_at=DAY1),
        Item(source="hn", external_id="3", title="Good news today",
             url="https://example.com/u3", published_at=DAY2),
        Item(source="techcrunch", external_id="4", title="Good good day",
             url="https://example.com/u4", published_at=DAY1),
        # Same canonical URL as item 1, different source: the pair
        # must cluster into one story spread across 2 sources. (The
        # title differs slightly because the store's L1 content hash
        # would dedupe an identical title+URL pair at insert.)
        Item(source="rss", external_id="5", title="Good news spreads",
             url="https://example.com/u1", published_at=DAY2),
    ]


def _seeded_items() -> list[Item]:
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(str(Path(tmp) / "t.db"))
        try:
            store.insert_many(_items())
            return store.fetch_all()
        finally:
            store.close()


def test_source_sentiment_exact():
    rows = {r["source"]: r for r in cross.source_sentiment(_seeded_items())}
    hn = rows["hn"]
    assert hn["mentions"] == 3
    assert hn["mean"] == round((0.4 - 0.4 + 0.4) / 3, 4) == 0.1333
    assert (hn["positive"], hn["neutral"], hn["negative"]) == (2, 0, 1)
    tc = rows["techcrunch"]
    assert tc["mentions"] == 1 and tc["mean"] == round(4 / 7, 4) == 0.5714
    assert rows["rss"]["mean"] == 0.4


def test_source_day_top_exact():
    top = cross.source_day_top(_seeded_items())
    assert top[0] == {"source": "hn", "date": "2026-10-12", "mentions": 2}
    cells = {(r["source"], r["date"]): r["mentions"] for r in top}
    assert cells[("hn", "2026-10-13")] == 1
    assert cells[("techcrunch", "2026-10-12")] == 1
    assert cells[("rss", "2026-10-13")] == 1
    assert len(top) == 4  # exactly four non-empty cells exist


def test_top_stories_spread():
    stories = cross.top_stories_spread(_seeded_items())
    assert len(stories) == 1, f"expected one multi-item story, got {stories}"
    story = stories[0]
    assert story["label"] in {"Good news", "Good news spreads"}  # medoid
    assert story["mentions"] == 2
    assert story["source_count"] == 2
    assert story["sources"] == {"hn": 1, "rss": 1}


def test_keyword_cooccurrence_exact():
    pairs = cross.keyword_cooccurrence(_seeded_items())
    # (good, news): titles 1, 3, 5 -> 3; every other pair appears once.
    assert pairs[0] == {"pair": ["good", "news"], "titles": 3}
    rest = {tuple(r["pair"]): r["titles"] for r in pairs[1:]}
    assert rest == {("bad", "news"): 1, ("day", "good"): 1,
                    ("good", "today"): 1, ("news", "today"): 1,
                    ("good", "spreads"): 1, ("news", "spreads"): 1}


def test_cross_analysis_bundle_and_empty():
    bundle = cross.cross_analysis(_seeded_items())
    assert set(bundle) == {"source_sentiment", "source_day_top",
                           "top_stories", "keyword_pairs"}
    empty = cross.cross_analysis([])
    assert empty["source_sentiment"] == []
    assert empty["source_day_top"] == []
    assert empty["top_stories"] == []
    assert empty["keyword_pairs"] == []


if __name__ == "__main__":
    test_source_sentiment_exact()
    test_source_day_top_exact()
    test_top_stories_spread()
    test_keyword_cooccurrence_exact()
    test_cross_analysis_bundle_and_empty()
    print("test_cross: 5/5 PASS")
