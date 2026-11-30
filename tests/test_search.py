"""Smoke tests for the FTS5 full-text search layer (echowatch.search).

Run with pytest, or directly (no pytest needed):

    python3 tests/test_search.py
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch import search as search_layer
from echowatch.models import Item


def _sample_items() -> list[Item]:
    return [
        Item(
            source="hn",
            external_id="1",
            title="AI agents take over support queues",
            url="https://example.com/a",
            text="Teams now route tickets to autonomous agents.",
        ),
        Item(
            source="hn",
            external_id="2",
            title="Bakery wins city award",
            url="https://example.com/b",
            text="Sourdough takes the prize this year.",
        ),
    ]


def test_search_hits_one_of_two():
    with tempfile.TemporaryDirectory() as tmp:
        conn = search_layer.connect(str(Path(tmp) / "t.db"))
        try:
            search_layer.index_items(conn, _sample_items())
            hits = search_layer.search(conn, "agents")
            assert len(hits) == 1, f"expected 1 hit, got {len(hits)}"
            assert hits[0].item_key == "hn:1"
            assert "agents" in hits[0].snippet
            assert search_layer.search(conn, "nonexistentterm") == []
        finally:
            conn.close()


def test_search_db_convenience():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        conn = search_layer.connect(db)
        search_layer.index_items(conn, _sample_items())
        conn.close()
        assert len(search_layer.search_db(db, "sourdough")) == 1


if __name__ == "__main__":
    test_search_hits_one_of_two()
    test_search_db_convenience()
    print("test_search: 2/2 PASS")
