"""Handler-level tests for the web dashboard (echowatch.web.app).

No server, no FastAPI needed: the handlers are framework-free
functions, called here directly against a temporary store filled
with known items. Real-data assertions (counts, sources, search
hits, spike events) rather than shape-only checks.

Run with pytest, or directly (no pytest needed):

    python3 tests/test_web_handlers.py
"""

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.models import Item
from echowatch.store import Store
from echowatch.web import app as web


def _seed(db_path: str) -> None:
    """9 items: a 6-item burst 10 days ago, 1 item 3 days ago, 2 today."""
    now = datetime.now(timezone.utc)
    store = Store(db_path)
    n = 0

    def add(title: str, text: str, when: datetime) -> None:
        nonlocal n
        n += 1
        store.insert(
            Item(
                source="hn",
                external_id=str(n),
                title=title,
                url=f"https://example.com/{n}",
                author="tester",
                text=text,
                published_at=when,
            )
        )

    for k in range(6):
        add(f"AI agents burst story {k}", "agents everywhere", now - timedelta(days=10))
    add("AI agents weekly recap", "agents again", now - timedelta(days=3))
    add("AI agents ship today", "agents live now", now)
    add("Bakery wins award", "sourdough", now)
    store.close()


def test_overview_reads_real_store():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        _seed(db)
        ov = web.overview(db)
        assert ov["mention_volume"]["total"] == 9
        assert ov["mention_volume"]["today_utc"] == 2
        assert ov["mention_volume"]["last_24h"] == 2
        assert ov["sources"] == [{"source": "hn", "count": 9}]
        assert ov["hot_events"], "burst day must surface as a hot event"
        assert ov["hot_events"][0]["mentions"] == 6
        sd = ov["sentiment_distribution"]
        assert sd["backend"] == "lexicon"  # labeled caliber, never unlabeled
        assert sd["positive"] + sd["neutral"] + sd["negative"] == 9
        assert len(ov["latest_mentions"]) == 5


def test_mentions_store_and_search_paths():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        _seed(db)
        plain = web.mentions(db)
        assert plain["data_sources"] == ["store"]
        assert len(plain["items"]) == 9
        hits = web.mentions(db, q="agents")
        assert hits["data_sources"] == ["search"]
        assert len(hits["items"]) == 8  # every item but the bakery one
        assert all("agents" in h["snippet"] or "agents" in h["title"].lower() for h in hits["items"])
        assert hits["items"][0]["source"] == "hn"
        assert web.mentions(db, q="nonexistentterm")["items"] == []


def test_events_and_briefs_and_settings():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        _seed(db)
        ev = web.events(db)
        # Burst day leads (ratio 6.0); today's 2 items also spike
        # against the sparse median-0 baseline - same caliber as
        # report.weekly.compute_hot_events, not a bug.
        assert len(ev["events"]) >= 1
        assert ev["events"][0]["mentions"] == 6
        assert ev["events"][0]["ratio_vs_baseline"] == 6.0

        assert web.briefs(db)["briefs"] == []
        folder = Path(tmp) / "briefs"
        folder.mkdir()
        (folder / "brief-AI-7d.md").write_text("# brief", encoding="utf-8")
        br = web.briefs(db)
        assert len(br["briefs"]) == 1
        assert br["briefs"][0]["name"] == "brief-AI-7d.md"
        assert br["briefs"][0]["format"] == "markdown"

        se = web.settings(db)
        assert se["app"]["name"] == "EchoWatch"
        assert se["store"]["total_items"] == 9
        assert se["store"]["sources"] == ["hn"]
        assert len(se["subscriptions"]) == 5  # scheduler.DEFAULT_SCHEDULES
        assert "spike_ratio" in se["alert_rules"]["known_metrics"]


if __name__ == "__main__":
    test_overview_reads_real_store()
    test_mentions_store_and_search_paths()
    test_events_and_briefs_and_settings()
    print("test_web_handlers: 3/3 PASS")
