"""One mention's page: full text, why its score, triage in place, history."""

from __future__ import annotations

import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from echowatch.models import Item  # noqa: E402
from echowatch.store import Store  # noqa: E402
from test_customer_ops import _app, _request  # noqa: E402


def _db(tmp: str) -> str:
    db = str(Path(tmp) / "a.db")
    store = Store(db)
    store.insert(Item(source="hn", external_id="42", title="Great launch, terrible outage",
                      url="https://example.com/42", author="alice",
                      text="The launch went great.\nThen a terrible outage hit.",
                      published_at=datetime.now(timezone.utc)))
    store.close()
    return db


def test_mention_detail_explains_score_and_triages_in_place():
    with tempfile.TemporaryDirectory() as tmp:
        app = _app(_db(tmp))
        if app is None:
            return
        listing = _request(app, "GET", "/mentions")[2].decode()
        link = re.search(r'href="(/mention\?[^"]+)"', listing).group(1).replace("&amp;", "&")
        status, _, body = _request(app, "GET", link)
        page = body.decode()
        assert status == 200 and "Then a terrible outage hit." in page and "https://example.com/42" in page
        assert "<b>great</b>" in page and "<b>terrible</b>" in page  # the words behind the score
        self_url = re.search(r'name="back" value="([^"]+)"', page).group(1).replace("&amp;", "&")
        status, headers, _ = _request(app, "POST", "/triage", {"referer": "http://testserver/mention"},
                                      f"key=hn%3A42&status=todo&back={quote(self_url)}".encode())
        assert status == 303 and headers["location"].startswith("/mention?")  # back to this page
        page = _request(app, "GET", headers["location"])[2].decode()
        assert 'aria-pressed="true"' in page and "status=todo" in page  # pressed + in the history


def test_mention_detail_unknown_key_and_hostile_back():
    with tempfile.TemporaryDirectory() as tmp:
        app = _app(_db(tmp))
        if app is None:
            return
        page = _request(app, "GET", "/mention?key=hn%3Anope")[2].decode()
        assert "找不到这条提及" in page
        page = _request(app, "GET", "/mention?key=hn%3A42&back=https%3A%2F%2Fevil.example")[2].decode()
        assert "evil.example" not in page and 'href="/mentions"' in page


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_mention_detail: {len(tests)}/{len(tests)} PASS")
