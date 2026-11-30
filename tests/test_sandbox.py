"""Sandbox demo: private per-visitor copies, writes inside, nothing outside."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from echowatch.store import Store  # noqa: E402
from echowatch.web import pages  # noqa: E402
from echowatch.workspace import Workspace  # noqa: E402
from test_customer_ops import _items, _request  # noqa: E402


def _snapshot(tmp: str) -> str:
    db = str(Path(tmp) / "snap" / "demo.db")
    Path(db).parent.mkdir()
    store = Store(db)
    for it in _items():
        store.insert(it)
    store.close()
    return db


def _snapshot_path(tmp: str) -> str:
    return str(Path(tmp) / "snap" / "demo.db")


def _dispatcher(tmp: str, **kw):
    try:
        from echowatch.web.sandbox import SandboxDispatcher
        return SandboxDispatcher(_snapshot(tmp), str(Path(tmp) / "boxes"), **kw)
    except (ImportError, RuntimeError):  # pragma: no cover - web group not installed
        return None


def _cookie(headers: dict) -> dict:
    return {"cookie": headers["set-cookie"].split(";")[0]}


def test_sandbox_visitors_get_private_writable_copies():
    os.environ["ECHOWATCH_SANDBOX"] = "1"
    try:
        assert pages.sandbox_mode() and pages.demo_mode()
        with tempfile.TemporaryDirectory() as tmp:
            sb = _dispatcher(tmp)
            if sb is None:
                return
            status, headers, body = _request(sb, "GET", "/")
            assert status == 200 and "沙盒演示" in body.decode() and "/sandbox/reset" in body.decode()
            assert "HttpOnly" in headers["set-cookie"] and "SameSite=Lax" in headers["set-cookie"]
            home = body.decode()  # first page tells a newcomer how to search, with one-click examples
            assert "第一次来？这样用" in home and "/mentions?q=Claude" in home and "如：Claude" in home
            # a word outside the snapshot explains why it is empty and offers words that work
            from urllib.parse import quote
            miss = _request(sb, "GET", "/mentions?q=" + quote("苗家辉"))[2].decode()
            assert "不会现场上网去搜" in miss and "/live/search" in miss and "/mentions?q=" in miss
            alice = _cookie(headers)
            box = alice["cookie"].split("=")[1]

            # a write lands in alice's copy only
            status, headers, _ = _request(sb, "POST", "/subscriptions/save",
                                          {**alice, "referer": "http://testserver/subscriptions"},
                                          b"name=Zorblax&any_terms=zorblax")
            assert status == 303 and "set-cookie" not in headers
            ws = Workspace(str(Path(tmp) / "boxes" / box / "echowatch.db"))
            assert [s.name for s in ws.subscriptions()] == ["Zorblax"]
            ws.close()
            assert "Zorblax" in _request(sb, "GET", "/subscriptions", alice)[2].decode()
            _, bob_headers, bob_body = _request(sb, "GET", "/subscriptions")
            assert "Zorblax" not in bob_body.decode() and _cookie(bob_headers) != alice
            ws = Workspace(_snapshot_path(tmp))
            assert ws.subscriptions() == []  # the snapshot itself is never touched
            ws.close()

            # authors stay pseudonymized, outbound and admin paths stay closed
            assert "bob" not in _request(sb, "GET", "/mentions.csv", alice)[2].decode()
            settings = _request(sb, "GET", "/settings", alice)[2].decode()
            assert box not in settings and "echowatch.db" not in settings  # no server paths on a public demo
            for path in ("/sources/collect", "/alerts/check", "/alerts/rules/test", "/ai/run",
                         "/users/save", "/tokens/create", "/import", "/retention/prune"):
                status, headers, _ = _request(sb, "POST", path, {**alice, "referer": "http://testserver/"}, b"x=1")
                assert status == 303 and "sandbox" in headers["location"], path
            assert _request(sb, "GET", "/backup.db", alice)[0] == 403
            assert _request(sb, "GET", "/api/v1/mentions", alice)[0] == 403

            # reset: fresh copy, new cookie, the old folder is gone
            status, headers, _ = _request(sb, "POST", "/sandbox/reset",
                                          {**alice, "origin": "http://testserver"})
            assert status == 303 and headers["location"].startswith("/?msg=sandbox")
            assert _cookie(headers) != alice and not (Path(tmp) / "boxes" / box).exists()
            assert _request(sb, "POST", "/sandbox/reset", {**alice, "origin": "http://evil.example"})[0] == 403
    finally:
        del os.environ["ECHOWATCH_SANDBOX"]


def test_sandbox_caps_and_expires_boxes():
    os.environ["ECHOWATCH_SANDBOX"] = "1"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            sb = _dispatcher(tmp, max_boxes=2, idle_hours=1)
            if sb is None:
                return
            a, _, fresh = sb.app_for(None, now=0)
            assert fresh
            assert sb.app_for(a, now=10)[2] is False  # known cookie: same box
            b, _, _ = sb.app_for(None, now=20)
            c, _, _ = sb.app_for(None, now=30)
            assert list(sb.boxes) == [b, c] and not (Path(tmp) / "boxes" / a).exists()  # oldest dropped
            sb.app_for(c, now=30 + 3601)  # b idle past its lifetime
            assert list(sb.boxes) == [c]
            assert sb.app_for("../../etc", now=4000)[2] is True  # junk cookie: new box, never a path
    finally:
        del os.environ["ECHOWATCH_SANDBOX"]


def test_sandbox_reads_never_copy_and_copies_are_rate_limited():
    from echowatch.web import sandbox

    os.environ["ECHOWATCH_SANDBOX"] = "1"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            sb = _dispatcher(tmp, max_boxes=3)
            if sb is None:
                return
            alice = _cookie(_request(sb, "POST", "/subscriptions/save", {"referer": "http://testserver/subscriptions"},
                                     b"name=Mine&any_terms=mine")[1])
            # crawlers and probes never keep a cookie: their reads must not cost a copy or evict anyone (#49)
            for _ in range(20):
                assert _request(sb, "GET", "/mentions")[0] == 200
            assert len(sb.boxes) == 1 and "Mine" in _request(sb, "GET", "/subscriptions", alice)[2].decode()
            assert (Path(tmp) / "boxes" / sandbox.PRISTINE).is_dir() and sandbox.PRISTINE not in sb.boxes
            codes = [_request(sb, "POST", "/subscriptions/save", {"referer": "http://testserver/"}, b"name=x&any_terms=x")[0]
                     for _ in range(sandbox.BOXES_PER_HOUR)]
            assert codes[:-1] == [303] * (sandbox.BOXES_PER_HOUR - 1) and codes[-1] == 429
    finally:
        del os.environ["ECHOWATCH_SANDBOX"]


def test_sandbox_copies_fit_a_disk_budget():
    os.environ["ECHOWATCH_SANDBOX"] = "1"
    os.environ["ECHOWATCH_SANDBOX_DISK_MB"] = "1"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            snap = Path(_snapshot(tmp))
            with open(snap, "ab") as f:  # a 300 KB snapshot: three copies fit in 1 MB, not forty
                f.write(b"\0" * 300_000)
            from echowatch.web.sandbox import SandboxDispatcher
            sb = SandboxDispatcher(str(snap), str(Path(tmp) / "boxes"), max_boxes=40)
            assert sb.max_boxes == 3
    finally:
        del os.environ["ECHOWATCH_SANDBOX"], os.environ["ECHOWATCH_SANDBOX_DISK_MB"]


def test_sandbox_full_disk_degrades_instead_of_failing_every_page():
    """#49: with /tmp full, every request answered 500 and the demo was down."""
    import errno
    import shutil

    os.environ["ECHOWATCH_SANDBOX"] = "1"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            sb = _dispatcher(tmp)
            if sb is None:
                return
            assert _request(sb, "GET", "/")[0] == 200  # the pristine copy exists before the disk fills
            real = shutil.copyfile

            def full(*args, **kwargs):
                raise OSError(errno.ENOSPC, "No space left on device")

            shutil.copyfile = full
            try:
                for path in ("/", "/healthz", "/version", "/mentions"):
                    assert _request(sb, "GET", path)[0] == 200, path  # reading keeps working
                status, _, body = _request(sb, "POST", "/subscriptions/save",
                                           {"referer": "http://testserver/subscriptions"}, b"name=x&any_terms=x")
                assert status == 503 and b"not saved" in body  # a write says so, nothing half-copied stays
                assert not any(p.name != "_pristine" for p in (Path(tmp) / "boxes").iterdir())
            finally:
                shutil.copyfile = real
            assert _request(sb, "POST", "/subscriptions/save", {"referer": "http://testserver/subscriptions"},
                            b"name=x&any_terms=x")[0] == 303  # space back: copies work again
    finally:
        del os.environ["ECHOWATCH_SANDBOX"]


def test_sandbox_live_search_is_private_quota_bound_and_finds_cjk_names():
    from datetime import datetime, timezone
    from urllib.parse import quote

    from echowatch import collect
    from echowatch.models import Item
    from echowatch.web import app as web

    calls: list[tuple[str, str]] = []

    class Fake:
        def __init__(self, source):
            self.source = source

        def fetch(self, keyword, since=None):
            calls.append((self.source, keyword))
            return [Item(source=self.source, external_id=f"{self.source}-{len(calls)}",
                         title=f"新闻：{keyword}今天发布了新产品", url=f"https://example.com/{len(calls)}",
                         author="someone", text="", published_at=datetime.now(timezone.utc))]

    real_resolve, real_limiter = collect.resolve_collector, web._LIVE_LIMITER
    collect.resolve_collector = lambda source, config_dir: Fake(source)
    os.environ["ECHOWATCH_SANDBOX"] = "1"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            sb = _dispatcher(tmp)
            if sb is None:
                return
            web._LIVE_LIMITER = web.RateLimiter(web.LIVE_SEARCH_PER_HOUR, window=3600)
            alice = _cookie(_request(sb, "GET", "/")[1])
            post = {**alice, "referer": "http://testserver/mentions", "content-type": "application/x-www-form-urlencoded"}
            body = ("q=" + quote("苗家辉")).encode()
            status, headers, _ = _request(sb, "POST", "/live/search", post, body)
            assert status == 303 and "live+search+done" in headers["location"]
            assert {s for s, _ in calls} == set(collect.LIVE_SOURCES_CJK) and all(k == "苗家辉" for _, k in calls)
            page = _request(sb, "GET", headers["location"], alice)[2].decode()
            # found although FTS5 cannot split a CJK run: the substring fallback (match is <mark>ed)
            assert "现场搜索完成，新增提及：3" in page and "3 条结果" in page and "今天发布了新产品" in page
            assert page.index('class="sres"') < page.index('action="/live/search"')  # results first, web search after
            assert "0 条结果" in _request(sb, "GET", "/mentions?q=" + quote("苗家辉"))[2].decode()  # bob: private
            for _ in range(2):
                assert "live+search+done" in _request(sb, "POST", "/live/search", post, body)[1]["location"]
            assert "limit+reached" in _request(sb, "POST", "/live/search", post, body)[1]["location"]  # 4th: quota
            # a fresh box (reset / new cookie) from the same address still hits the hourly cap
            for _ in range(8):  # stays under BOXES_PER_HOUR new copies for this address
                loc = _request(sb, "POST", "/live/search", {"referer": "http://testserver/"}, body)[1]["location"]
            assert "limit+reached" in loc
            # the network cap counts attempts: alice's 3 runs + her refused 4th, then 2 more from
            # fresh boxes reach 6; so 5 searches ran in all, each hitting every live source once
            assert len(calls) == 5 * len(collect.LIVE_SOURCES_CJK)
    finally:
        collect.resolve_collector, web._LIVE_LIMITER = real_resolve, real_limiter
        del os.environ["ECHOWATCH_SANDBOX"]


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_sandbox: {len(tests)}/{len(tests)} PASS")
