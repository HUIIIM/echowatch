"""Dashboard write path and v2.1 pages: actions, CSRF/redirect guards,
CSV export, receipts, distance-to-next, every page in both languages.

Run with pytest, or directly: python3 tests/test_web_actions.py
"""

import csv
import io
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.models import Item
from echowatch.store import Store
from echowatch.web import actions, pages, views
from echowatch.web import app as web
from echowatch.workspace import Workspace


def _db(tmp: str) -> str:
    db = str(Path(tmp) / "t.db")
    store = Store(db)
    now = datetime.now(timezone.utc)
    for k in range(28):
        store.insert(Item("hn", f"h{k}", f"acme steady {k}", f"https://x/h{k}", author="old",
                          published_at=now - timedelta(days=8 + k)))
    for k in range(10):
        store.insert(Item("hn", f"n{k}", f"Acme launch great news {k}", f"https://x/n{k}",
                          author="spambot" if k < 3 else "reporter", published_at=now - timedelta(hours=k)))
    store.close()
    return db


def _msg(target: str) -> str:
    m = re.search(r"msg=([^&]*)", target)
    return m.group(1) if m else ""


def test_guards():
    assert web.same_origin({"origin": "http://127.0.0.1:8321"}, "127.0.0.1:8321")
    assert not web.same_origin({"origin": "https://evil.example"}, "127.0.0.1:8321")
    assert not web.same_origin({"referer": "https://evil.example/x"}, "127.0.0.1:8321")
    assert web.same_origin({}, "127.0.0.1:8321")  # curl / cron on the box
    assert actions._safe_back({"back": "//evil.example"}, "/x") == "/x"
    assert actions._safe_back({"back": "https://evil.example"}, "/x") == "/x"
    assert actions._safe_back({"back": "/mentions?q=a"}, "/x") == "/mentions?q=a"
    assert web.parse_form(b"a=1&a=2&b=%E4%B8%AD") == {"a": "2", "b": "中"}


def test_subscription_triage_mute_flow():
    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        assert "error" in _msg(actions.save_subscription(db, {"name": "x"}))  # no terms
        assert _msg(actions.save_subscription(db, {"name": "Acme", "any_terms": "acme", "src_hn": "hn"})) == "saved"
        assert "error" in _msg(actions.save_subscription(db, {"name": "Acme", "any_terms": "acme"}))  # duplicate
        ws = Workspace(db)
        sub = ws.subscriptions()[0]
        ws.close()
        assert sub.sources == ["hn"]

        ov = pages.overview_page(db, sub=str(sub.id), window="7d")
        assert ov["sit"].count == 10 and ov["sit"].keyword == "Acme"
        # mute the spammer: every number drops by 3 at once
        actions.add_mute(db, {"kind": "author", "value": "SpamBot"})
        ov = pages.overview_page(db, sub=str(sub.id), window="7d")
        assert ov["sit"].count == 7 and ov["muted"] == 3

        rows = pages.mentions_page(db, sub=str(sub.id), window="7d")["rows"]
        key = rows[0]["key"]
        actions.triage(db, {"key": key, "status": "todo", "tags": "pr, legal", "note": "reply"})
        actions.bulk_triage(db, {"status": "done", "k_1": rows[1]["key"], "k_2": rows[2]["key"]})
        actions.triage(db, {"key": rows[3]["key"], "status": "ignored"})
        mp = pages.mentions_page(db, sub=str(sub.id), window="7d")
        assert mp["status_counts"] == {"new": 3, "todo": 1, "done": 2, "ignored": 1}
        assert len(mp["rows"]) == 6  # inbox hides ignored
        assert len(pages.mentions_page(db, sub=str(sub.id), window="7d", status="all")["rows"]) == 7
        todo = pages.mentions_page(db, sub=str(sub.id), window="7d", status="todo")["rows"]
        assert todo[0]["tags"] == ["pr", "legal"] and todo[0]["note"] == "reply"
        assert "error" in _msg(actions.triage(db, {"key": "nokey", "status": "todo"}))

        text = pages.mentions_csv(db, sub=str(sub.id), window="7d", status="all")
        data = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
        assert data[0][0] == "item_key" and len(data) == 8
        assert {r[9] for r in data[1:]} == {"new", "todo", "done", "ignored"}
        assert all(r[8] == "lexicon-estimate" for r in data[1:])


def test_receipt_is_reproducible_and_distance_is_exact():
    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        store = Store(db)
        items = store.fetch_all()
        store.close()
        now = datetime.now(timezone.utc)
        a = views.situation(items, window="7d", now=now)
        b = views.situation(list(reversed(items)), window="7d", now=now)
        assert views.receipt(a)["digest"] == views.receipt(b)["digest"]  # order-independent
        c = views.situation(items[1:], window="7d", now=now)  # drop the newest (in-window) mention
        assert views.receipt(c)["digest"] != views.receipt(a)["digest"]  # any input change shows
        d = views.distance_to_next(a)
        # baseline: 28 steady items over the 28 days before the window -> 1/day -> 7 per 7d window.
        if a.verdict == "calm":
            assert d["next"] == "watch"
            assert d["volume_gap"] == max(0, 11 - a.ratio_count)  # ceil(1.5 * 7) = 11
        api = web.receipt_api(db, window="7d")
        assert api["receipt"]["caliber"] == views.CALIBER_VERSION


def test_alert_rule_and_annotation_actions():
    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        assert "error" in _msg(actions.save_alert_rule(db, {"webhook_url": "file:///etc/passwd"}))
        assert "error" in _msg(actions.save_alert_rule(db, {"quiet_start": "25"}))
        assert "error" in _msg(actions.save_alert_rule(db, {"tz_offset_hours": "20"}))
        assert _msg(actions.save_alert_rule(db, {"min_level": "watch"})) == "saved"
        sent = []
        target = actions.check_alerts(db, {}, post=lambda url, payload: sent.append(payload) or 200)
        assert "checked+1" in target or "checked 1" in target
        assert _msg(actions.add_annotation(db, {"day": "2026-10-21", "label": "launch"})) == "annotated"
        assert "error" in _msg(actions.add_annotation(db, {"day": "bad", "label": "x"}))


def test_every_page_renders_in_both_languages():
    try:
        import jinja2  # noqa: F401
    except ImportError:  # pragma: no cover
        print("skip: jinja2 not installed")
        return
    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        actions.save_subscription(db, {"name": "Acme", "any_terms": "acme"})
        actions.save_subscription(db, {"name": "Globex", "any_terms": "globex"})
        actions.save_alert_rule(db, {"min_level": "watch"})
        actions.check_alerts(db, {})
        for path, builder, template in web.PAGES:
            for lang in ("zh", "en"):
                out = web.render_page(template, builder(db, lang=lang))
                visible = re.sub(r"<[^>]+>", " ", out)
                assert "None" not in visible, (path, lang)
                assert "Traceback" not in visible
        cmp = pages.compare_page(db, window="30d")
        assert cmp["rows"][0]["sub"].name == "Acme"
        assert cmp["rows"][0]["share"] == 1.0  # Globex has no mentions
        pre = pages.subscriptions_page(db, name="t", any_terms="acme", exclude_terms="launch", preview="1")
        assert pre["preview"]["count"] == 0 and pre["preview"]["excluded"] == 10


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_web_actions: {len(tests)}/{len(tests)} PASS")
