"""Collection runner, built-in scheduler, CSV import, retention, sessions, audit.

No network: collectors are stubbed. Run with pytest, or directly:
python3 tests/test_collect_import_auth.py
"""

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch import collect
from echowatch.importer import import_csv, parse_csv
from echowatch.models import Item
from echowatch.store import Store
from echowatch.web import actions, pages
from echowatch.web import app as web
from echowatch.workspace import Subscription, Workspace

NOW = datetime.now(timezone.utc)


class _Stub:
    calls: list = []

    def fetch(self, keyword, since=None):
        _Stub.calls.append(keyword)
        return [Item("stub", f"{keyword}-{k}", f"{keyword} news {k}", f"https://x/{keyword}/{k}",
                     published_at=NOW - timedelta(hours=k)) for k in range(3)]


class _Broken:
    def fetch(self, keyword, since=None):
        raise OSError("endpoint down")


def _with_stubs(fn):
    saved = dict(collect.COLLECTORS)
    collect.COLLECTORS.clear()
    collect.COLLECTORS.update({"stub": _Stub, "broken": _Broken})
    saved_defaults = set(collect.DEFAULT_ENABLED)
    saved_sleep = collect.sleep
    collect.sleep = lambda seconds: None
    collect.DEFAULT_ENABLED.clear()
    collect.DEFAULT_ENABLED.update({"stub", "broken"})
    try:
        fn()
    finally:
        collect.COLLECTORS.clear()
        collect.COLLECTORS.update(saved)
        collect.DEFAULT_ENABLED.clear()
        collect.DEFAULT_ENABLED.update(saved_defaults)
        collect.sleep = saved_sleep


def test_collection_round_logs_every_run_and_survives_failures():
    def body():
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "c.db")
            empty_configs = str(Path(tmp) / "no-configs")
            ws = Workspace(db)
            ws.save_subscription(Subscription(None, "Acme", ["acme", "acme ai"]))
            ws.save_subscription(Subscription(None, "Globex", ["globex", "ACME"]))  # duplicate term, other case
            assert collect.search_terms(ws) == ["acme", "acme ai", "globex"]
            ws.close()
            _Stub.calls = []
            results = collect.collect_subscriptions(db, empty_configs)
            assert len(results) == 6  # 3 terms x 2 sources
            assert sorted(_Stub.calls) == ["acme", "acme ai", "globex"]
            ok = [r for r in results if not r["error"]]
            bad = [r for r in results if r["error"]]
            assert len(ok) == 3 and all(r["inserted"] == 3 for r in ok)
            assert len(bad) == 3 and all("OSError" in r["error"] for r in bad)
            assert Store(db).count() == 9
            ws = Workspace(db)
            assert len(ws.collection_runs()) == 6 and ws.get_setting("last_collection_at")
            ws.set_source_enabled("broken", False)
            ws.close()
            assert len(collect.collect_subscriptions(db, empty_configs)) == 3  # switch respected
            assert collect.run_one(db, "nope", "x", empty_configs)["error"].startswith("unknown source")

    _with_stubs(body)


def test_scheduler_due_logic():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "s.db")
        sched = collect.AutoScheduler(db)
        assert not sched.due()  # off by default
        ws = Workspace(db)
        ws.set_setting("auto_collect", "1")
        ws.set_setting("collect_interval_minutes", "30")
        ws.close()
        assert sched.due()  # never ran
        ws = Workspace(db)
        ws.set_setting("last_collection_at", (NOW - timedelta(minutes=10)).isoformat())
        ws.close()
        assert not sched.due(NOW)
        assert sched.due(NOW + timedelta(minutes=25))


def test_csv_import_recognizes_vendor_columns_and_dedupes():
    text = ("﻿Date;Headline;Url;Author;Full Text;Domain\n"
            "2026-10-20 10:00:00;Acme wins award;https://n.com/1;bob;great news;news.com\n"
            ";;https://b.io/2;al;body only, no title;blog.io\n"
            ";;;;;\n")
    items, report = parse_csv(text)
    assert report["columns"]["title"] == "Headline" and report["columns"]["source"] == "Domain"
    assert report["rows"] == 3 and report["skipped"] == 1
    assert items[0].published_at == datetime(2026, 10, 20, 10, 0, tzinfo=timezone.utc)
    assert items[1].title == "body only, no title" and items[1].published_at is None  # unknown stays unknown
    assert items[0].raw["imported_from"] == "csv"
    try:
        parse_csv("foo,bar\n1,2\n")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "i.db")
        assert import_csv(db, text)["inserted"] == 2
        assert import_csv(db, text)["inserted"] == 0  # re-import adds nothing
        target = actions.import_csv(db, {"csv": text.replace("1;", "9;"), "source": "bw"})
        assert "imported" in target


def test_retention_prunes_items_triage_and_fts():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "r.db")
        store = Store(db)
        store.insert(Item("hn", "old", "old story", "https://x/old", published_at=NOW - timedelta(days=400)))
        store.insert(Item("hn", "new", "new story", "https://x/new", published_at=NOW - timedelta(days=1)))
        store.close()
        pages.mentions_page(db, q="story", window="30d")  # builds the FTS index
        ws = Workspace(db)
        ws.set_triage("hn:old", status="todo")
        assert ws.prune(365) == 1
        assert "hn:old" not in ws.triage_map()
        (n,) = ws.conn.execute("SELECT COUNT(*) FROM items_fts").fetchone()
        assert n == 1
        try:
            ws.prune(0)
            raise AssertionError("expected ValueError")
        except ValueError:
            pass
        ws.close()


def test_sessions_and_audit():
    secret = b"k" * 32
    token = web.make_session(secret, now=1_000_000)
    assert web.valid_session(token, secret, now=1_000_000 + 60)
    assert not web.valid_session(token, secret, now=1_000_000 + 13 * 3600)  # expired
    assert not web.valid_session(token, b"other", now=1_000_000 + 60)  # wrong key
    assert not web.valid_session(token.replace(".", ".0"), secret, now=1_000_000 + 60)  # tampered
    assert not web.valid_session("", secret)
    detail = actions.audit_detail({"key": "hn:1", "status": "done", "csv": "x" * 999, "note": "secret"})
    assert detail == "key=hn:1; status=done"  # bulky / free-text fields never copied


def test_sources_and_settings_pages_render():
    try:
        import jinja2  # noqa: F401
    except ImportError:  # pragma: no cover
        return
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "p.db")
        ws = Workspace(db)
        ws.save_subscription(Subscription(None, "Acme", ["acme"]))
        ws.audit("dashboard", "test")
        ws.close()
        for lang in ("zh", "en"):
            out = web.render_page("sources.html", pages.sources_page(db, lang=lang, config_dir="configs"))
            assert "google-news" in out and "X / Twitter" in out
            out = web.render_page("settings.html", pages.settings_page(db, lang=lang))
            assert "/backup.db" in out and "dashboard" in out
            assert "login" in web.render_page("login.html", {**pages.shell("/login", lang, {}), "next": "/",
                                                             "error": None, "auth_on": True}).lower()
        ov = pages.overview_page(db)
        assert ov["empty_store"] is True


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_collect_import_auth: {len(tests)}/{len(tests)} PASS")
