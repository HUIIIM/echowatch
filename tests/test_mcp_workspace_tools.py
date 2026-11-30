"""MCP tools added in v2.1: situation, list_subscriptions, triage_mention.

Transport-free functions, called directly. Run with pytest, or directly:
python3 tests/test_mcp_workspace_tools.py
"""

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch import mcp_server
from echowatch.models import Item
from echowatch.store import Store
from echowatch.workspace import Subscription, Workspace


def test_situation_subscriptions_triage():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "m.db")
        store = Store(db)
        now = datetime.now(timezone.utc)
        for k in range(6):
            store.insert(Item("hn", str(k), f"Acme ships thing {k}", f"https://x/{k}",
                              published_at=now - timedelta(hours=k)))
        store.close()
        ws = Workspace(db)
        ws.save_subscription(Subscription(None, "Acme", ["acme"]))
        ws.close()

        assert mcp_server.list_subscriptions(db)[0]["name"] == "Acme"
        sit = mcp_server.situation(db, subscription="acme")  # case-insensitive name
        assert sit["scope"] == "Acme" and sit["mentions"] == 6
        assert len(sit["receipt"]["digest"]) == 64 and sit["verdict"] in ("calm", "watch", "elevated", "alert", "na")
        missing = mcp_server.situation(db, subscription="nope")
        assert "error" in missing and missing["subscriptions"] == ["Acme"]

        row = mcp_server.triage_mention(db, "hn:1", status="todo", tags="pr, legal")
        assert row["status"] == "todo" and row["tags"] == ["pr", "legal"]
        assert "error" in mcp_server.triage_mention(db, "bad-key", status="todo")
        assert "error" in mcp_server.triage_mention(db, "hn:1", status="archived")
        hit = mcp_server.search_mentions(Store(db), "acme")[0]
        assert ":" in mcp_server._item_to_dict(hit)["item_key"]


if __name__ == "__main__":
    test_situation_subscriptions_triage()
    print("test_mcp_workspace_tools: 1/1 PASS")
