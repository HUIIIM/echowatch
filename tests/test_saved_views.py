"""Saved views: name the mentions filters, reopen them in one click."""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from echowatch.store import Store  # noqa: E402
from echowatch.workspace import Workspace  # noqa: E402
from test_customer_ops import _app, _items, _request  # noqa: E402

FORM = {"referer": "http://testserver/mentions", "content-type": "application/x-www-form-urlencoded"}


def test_saved_view_roundtrip():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")
        store = Store(db)
        for it in _items():
            store.insert(it)
        store.close()
        app = _app(db)
        if app is None:
            return
        assert "/views/save" not in _request(app, "GET", "/mentions")[2].decode()  # nothing to save yet
        page = _request(app, "GET", "/mentions?q=acme&pol=neu&window=7d")[2].decode()
        assert 'action="/views/save"' in page
        status, headers, _ = _request(app, "POST", "/views/save", FORM,
                                      b"name=Acme  neutral&q=acme&pol=neu&window=7d&evil=1")
        assert status == 303 and headers["location"].startswith("/mentions?q=acme&pol=neu&window=7d&msg=view")
        ws = Workspace(db)
        assert ws.saved_views() == [{"id": 1, "name": "Acme neutral",
                                     "params": {"q": "acme", "pol": "neu", "window": "7d"}}]
        ws.close()
        page = _request(app, "GET", headers["location"])[2].decode()
        assert "视图已保存" in page and re.search(r'class="vchip on"><a href="[^"]*q=acme[^"]*" aria-current', page)
        assert 'action="/views/save"' not in page  # already saved: no second save box
        assert 'class="vchip on"' not in _request(app, "GET", "/mentions?q=acme")[2].decode()  # other filters
        # the same name updates instead of duplicating; empty name or filters are refused
        _request(app, "POST", "/views/save", FORM, b"name=Acme neutral&q=acme")
        ws = Workspace(db)
        assert [v["params"] for v in ws.saved_views()] == [{"q": "acme"}]
        ws.close()
        assert "error" in _request(app, "POST", "/views/save", FORM, b"name=&q=acme")[1]["location"]
        assert "error" in _request(app, "POST", "/views/save", FORM, b"name=x")[1]["location"]
        _request(app, "POST", "/views/delete", FORM, b"id=1&back=/mentions")
        ws = Workspace(db)
        assert ws.saved_views() == []
        ws.close()


if __name__ == "__main__":
    test_saved_view_roundtrip()
    print("test_saved_views: 1/1 PASS")
