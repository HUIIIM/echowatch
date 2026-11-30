"""Function-layer tests for the MCP tools (echowatch.mcp_server).

No server process is started; the tool functions are called directly
against a temporary store. Run directly:

    python3 tests/test_mcp_tools.py
"""

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch import mcp_server
from echowatch.models import Item
from echowatch.store import Store

NOW = datetime.now(timezone.utc)


def _seed(store: Store) -> None:
    store.insert_many([
        Item(source="hn", external_id="1", title="AI agents in production",
             url="https://example.com/1", text="Agents everywhere.",
             published_at=NOW - timedelta(hours=1)),
        Item(source="hn", external_id="2", title="More AI agent news",
             url="https://example.com/2", text="Agents again.",
             published_at=NOW - timedelta(hours=2)),
        Item(source="techcrunch", external_id="3", title="AI chips rally",
             url="https://example.com/3", text="Silicon for agents.",
             published_at=NOW - timedelta(hours=3)),
        Item(source="hn", external_id="4", title="Bakery wins award",
             url="https://example.com/4", text="Sourdough prize.",
             published_at=NOW - timedelta(hours=4)),
    ])


def test_search_mentions():
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(str(Path(tmp) / "t.db"))
        try:
            _seed(store)
            hits = mcp_server.search_mentions(store, "AI")
            titles = [i.title for i in hits]
            assert len(hits) == 3, f"expected 3 AI hits, got {titles}"
            assert "Bakery wins award" not in titles
            assert hits[0].title == "AI agents in production"  # newest first
        finally:
            store.close()


def test_sentiment_trend_is_honest():
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(str(Path(tmp) / "t.db"))
        try:
            _seed(store)
            rows = mcp_server.sentiment_trend(store, "AI", days=14)
            assert len(rows) == 14
            assert sum(r["count"] for r in rows) >= 3
            # Scores are real now (lexicon baseline in this key-less
            # environment) and every row names its backend; days with
            # mentions are scored, empty days stay null - no invented
            # numbers either way.
            assert all(r["backend"] in ("lexicon", "llm") for r in rows)
            for r in rows:
                if r["count"] > 0:
                    assert r["sentiment"] == "scored"
                    assert isinstance(r["mean_score"], float)
                    assert -1.0 <= r["mean_score"] <= 1.0
                else:
                    assert r["sentiment"] == "no_data"
                    assert r["mean_score"] is None
        finally:
            store.close()


def test_hot_events_and_brief():
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(str(Path(tmp) / "t.db"))
        try:
            # Anchor all spike items to yesterday at midday: always a
            # single past calendar date, always inside the 7d window.
            day = NOW.date() - timedelta(days=1)
            base = datetime(day.year, day.month, day.day, 10, 0,
                            tzinfo=timezone.utc)
            store.insert_many([
                Item(source="hn", external_id="1",
                     title="AI agents in production",
                     url="https://example.com/1", text="Agents everywhere.",
                     published_at=base),
                Item(source="hn", external_id="2", title="More AI agent news",
                     url="https://example.com/2", text="Agents again.",
                     published_at=base + timedelta(hours=1)),
                Item(source="techcrunch", external_id="3",
                     title="AI chips rally",
                     url="https://example.com/3", text="Silicon for agents.",
                     published_at=base + timedelta(hours=2)),
                Item(source="hn", external_id="4", title="Bakery wins award",
                     url="https://example.com/4", text="Sourdough prize.",
                     published_at=base + timedelta(hours=3)),
                Item(source="hn", external_id="5", title="Quiet day item",
                     url="https://example.com/5", text="Nothing much.",
                     published_at=base - timedelta(days=3)),
            ])
            events = mcp_server.hot_events(store)
            assert events, "expected a spike event for the seeded day"
            assert events[0]["mentions"] == 4
            brief = mcp_server.generate_brief(store, "AI", period="7d")
            assert "AI agents in production" in brief
            assert "Built by vertciti" in brief
            assert "https://vertciti.com" in brief
        finally:
            store.close()


if __name__ == "__main__":
    test_search_mentions()
    test_sentiment_trend_is_honest()
    test_hot_events_and_brief()
    print("test_mcp_tools: 3/3 PASS")
