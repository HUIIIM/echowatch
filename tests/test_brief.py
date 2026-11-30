"""Tests for the brief renderer (echowatch.report.weekly).

Run with pytest, or directly (no pytest needed):

    python3 tests/test_brief.py
"""

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.models import Item
from echowatch.report import weekly
from echowatch.store import Store

NOW = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)


def _seed(store: Store) -> None:
    items = [
        Item(source="hn", external_id="1", title="AI agents ship to prod",
             url="https://example.com/1", author="alice",
             text="Autonomous agents in production.",
             published_at=NOW - timedelta(hours=2)),
        Item(source="hn", external_id="2", title="AI agents get cheaper",
             url="https://example.com/2", author="bob",
             text="Agent inference costs fall.",
             published_at=NOW - timedelta(hours=3)),
        Item(source="techcrunch", external_id="3", title="AI funding round",
             url="https://example.com/3", author="carol",
             text="A big AI round closed today.",
             published_at=NOW - timedelta(hours=1)),
        Item(source="hn", external_id="4", title="Old AI post",
             url="https://example.com/4", text="Outside the window.",
             published_at=NOW - timedelta(days=30)),
    ]
    store.insert_many(items)


def test_brief_markdown_and_html():
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(str(Path(tmp) / "t.db"))
        try:
            _seed(store)
            data = weekly.build_brief_data(store, "AI", days=7, now=NOW)
            assert data.total == 3, f"expected 3 in period, got {data.total}"
            assert dict(data.sources) == {"hn": 2, "techcrunch": 1}
            assert data.top_mentions[0].title == "AI funding round"
            assert data.hot_events, "expected a spike on the seeded day"
            md = weekly.render_brief_markdown(data)
            for needle in ("## Overview", "## Daily trend", "## Sources",
                           "## Hot events", "## Top mentions",
                           "AI agents ship to prod",
                           weekly.FOOTER_TEXT, weekly.FOOTER_URL):
                assert needle in md, f"markdown brief missing {needle!r}"
            html_out = weekly.render_brief(store, "AI", period="7d", fmt="html")
            # render_brief uses wall-clock now; seeded NOW is close enough
            # to real now in test time terms only if run near 2026-10-13,
            # so just check structure + footer here.
            assert weekly.FOOTER_TEXT in html_out
            assert weekly.FOOTER_URL in html_out
            assert "<footer>" in html_out
        finally:
            store.close()


def test_render_weekly_report_legacy_signature():
    items = [
        Item(source="hn", external_id="1", title="AI agents ship",
             url="https://example.com/1", text="agents",
             published_at=NOW),
        Item(source="hn", external_id="2", title="Bakery award",
             url="https://example.com/2", text="sourdough",
             published_at=NOW),
    ]
    md = weekly.render_weekly_report("AI", items)
    assert "AI agents ship" in md
    assert "Bakery award" not in md
    assert weekly.FOOTER_TEXT in md


if __name__ == "__main__":
    test_brief_markdown_and_html()
    test_render_weekly_report_legacy_signature()
    print("test_brief: 2/2 PASS")
