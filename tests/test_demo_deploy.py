"""Vercel demo deployment: snapshot carry-over between builds and the cron refresh path."""

from __future__ import annotations

import gzip
import io
import json
import os
import sys
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "deploy" / "vercel"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _deploy  # noqa: E402
import build_snapshot  # noqa: E402

from echowatch.models import Item  # noqa: E402
from echowatch.store import Store  # noqa: E402
from test_customer_ops import _request  # noqa: E402

TOKEN = "t" * 40


async def _inner(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"dashboard"})


def _snapshot(path: Path, n: int, old: int = 0) -> None:
    store = Store(str(path))
    now = datetime.now(timezone.utc)
    for i in range(n + old):
        age = timedelta(days=40) if i < old else timedelta(hours=i)
        store.insert(Item(source="hn", external_id=str(i), title=f"mention {i}", url=f"https://e.x/{i}",
                          author="someone", published_at=now - age))
    store.close()


def test_deploy_paths_are_hidden_without_their_secret():
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "demo.db"
        _snapshot(snap, 3)
        app = _deploy.with_deploy_paths(_inner, snap)
        os.environ.pop("ECHOWATCH_SNAPSHOT_TOKEN", None)
        assert _request(app, "GET", "/_demo/snapshot", {"authorization": "Bearer "})[0] == 404
        os.environ["ECHOWATCH_SNAPSHOT_TOKEN"] = TOKEN
        try:
            assert _request(app, "GET", "/_demo/snapshot", {"authorization": "Bearer " + "x" * 40})[0] == 404
            assert _request(app, "GET", "/_demo/snapshot")[0] == 404
            status, headers, body = _request(app, "GET", "/_demo/snapshot?after=1", {"authorization": f"Bearer {TOKEN}"})
            rows = [json.loads(line) for line in gzip.decompress(body).splitlines()]
            assert status == 200 and headers["cache-control"] == "no-store" and [r[0] for r in rows] == [2, 3]
            os.environ["ECHOWATCH_SNAPSHOT_TOKEN"] = "short"  # too short to be a secret: off
            assert _request(app, "GET", "/_demo/snapshot", {"authorization": "Bearer short"})[0] == 404
        finally:
            del os.environ["ECHOWATCH_SNAPSHOT_TOKEN"]
        assert _request(app, "GET", "/_demo/refresh", {"authorization": f"Bearer {TOKEN}"})[0] == 404
        assert _request(app, "GET", "/")[2] == b"dashboard"


def test_cron_refresh_calls_the_deploy_hook():
    calls = []

    def fake_urlopen(req, timeout=0):
        calls.append((req.full_url, req.get_method()))
        return io.BytesIO(b"{}")

    real = urllib.request.urlopen
    urllib.request.urlopen = fake_urlopen
    os.environ.update(CRON_SECRET=TOKEN, ECHOWATCH_DEPLOY_HOOK="https://api.vercel.example/hook")
    try:
        app = _deploy.with_deploy_paths(_inner, Path("missing.db"))
        assert _request(app, "GET", "/_demo/refresh")[0] == 404 and not calls
        assert _request(app, "GET", "/_demo/refresh", {"authorization": f"Bearer {TOKEN}"})[0] == 200
        assert calls == [("https://api.vercel.example/hook", "POST")]
    finally:
        urllib.request.urlopen = real
        del os.environ["CRON_SECRET"], os.environ["ECHOWATCH_DEPLOY_HOOK"]


def test_build_carries_over_the_last_month_page_by_page():
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "previous.db"
        _snapshot(snap, 5, old=2)  # two mentions are 40 days old
        out = Path(tmp) / "demo.db"
        Store(str(out)).close()
        pages = []

        def fake_urlopen(req, timeout=0):
            assert req.get_header("Authorization") == f"Bearer {TOKEN}"
            after = int(req.full_url.rsplit("=", 1)[1])
            pages.append(after)
            return io.BytesIO(_deploy._snapshot_page(snap, after))

        real_open, real_out, real_page = urllib.request.urlopen, build_snapshot.OUT, _deploy.PAGE
        urllib.request.urlopen, build_snapshot.OUT, _deploy.PAGE = fake_urlopen, out, 3
        try:
            assert build_snapshot.carry_over("https://demo.example/", TOKEN) == 5
            assert build_snapshot.carry_over("https://demo.example/", TOKEN) == 0  # already there: no duplicates
        finally:
            urllib.request.urlopen, build_snapshot.OUT, _deploy.PAGE = real_open, real_out, real_page
        assert pages[:4] == [0, 3, 6, 7]  # 7 rows in pages of 3, then an empty page ends it
        store = Store(str(out))
        try:
            kept = store.fetch_all()
        finally:
            store.close()
        assert sorted(int(i.external_id) for i in kept) == [2, 3, 4, 5, 6] and kept[0].author == "someone"


def test_carry_over_drops_an_authors_repeats():
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "previous.db"
        conn_rows = [("bluesky", str(k), f"h{k}", "", f"https://bsky.app/{k}", "bot",
                      "Same feed post about Claude, again and again", datetime.now(timezone.utc).isoformat(),
                      datetime.now(timezone.utc).isoformat(), "{}") for k in range(5)]
        Store(str(snap)).close()
        import sqlite3
        conn = sqlite3.connect(snap)
        conn.executemany(f"INSERT INTO items ({build_snapshot.COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         conn_rows)  # stored before the repeat rule existed
        conn.commit()
        conn.close()
        out = Path(tmp) / "demo.db"
        Store(str(out)).close()

        def fake_urlopen(req, timeout=0):
            return io.BytesIO(_deploy._snapshot_page(snap, int(req.full_url.rsplit("=", 1)[1])))

        real_open, real_out = urllib.request.urlopen, build_snapshot.OUT
        urllib.request.urlopen, build_snapshot.OUT = fake_urlopen, out
        try:
            assert build_snapshot.carry_over("https://demo.example", TOKEN) == 1
        finally:
            urllib.request.urlopen, build_snapshot.OUT = real_open, real_out


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_demo_deploy: {len(tests)}/{len(tests)} PASS")
