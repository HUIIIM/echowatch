"""Customer-operation layer: alert channels and test sends, legacy schema
migration, display time zone, mentions paging, brief files, public demo mode.

No network: webhooks and SMTP are stubbed, HTTP routes are driven through the
ASGI app in-process. Run with pytest, or directly:
python3 tests/test_customer_ops.py
"""

import asyncio
import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch import alerting
from echowatch.models import Item
from echowatch.store import Store
from echowatch.web import actions, pages
from echowatch.workspace import AlertRule, Subscription, Workspace

NOW = datetime(2026, 10, 21, 12, 0, tzinfo=timezone.utc)


def _items(burst: int = 6) -> list[Item]:
    out = [Item("hn", f"h{k}", f"acme steady update {k}", f"https://x/h{k}", author=f"alice{k % 3}",
                published_at=NOW - timedelta(days=2 + k)) for k in range(28)]
    out += [Item("hn", f"b{k}", f"acme update {k}", f"https://x/b{k}", author="bob",
                 published_at=NOW - timedelta(hours=k % 20)) for k in range(burst)]
    return out


class _Post:
    def __init__(self, status=200, body=""):
        self.calls, self.status, self.body = [], status, body

    def __call__(self, url, payload):
        self.calls.append((url, payload))
        return self.status, self.body


def _ws(tmp: str) -> tuple[Workspace, int]:
    ws = Workspace(str(Path(tmp) / "a.db"))
    return ws, ws.save_subscription(Subscription(None, "Acme", ["acme"])).id


# ---- channels --------------------------------------------------------------

def test_detect_format_from_destination():
    assert alerting.detect_format("https://open.feishu.cn/open-apis/bot/v2/hook/x") == "feishu"
    assert alerting.detect_format("https://open.larksuite.com/open-apis/bot/v2/hook/x") == "feishu"
    assert alerting.detect_format("https://oapi.dingtalk.com/robot/send?access_token=x") == "dingtalk"
    assert alerting.detect_format("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=x") == "wecom"
    assert alerting.detect_format("https://hooks.slack.com/services/x") == "slack"
    assert alerting.detect_format("mailto:ops@example.com, cto@example.com") == "email"
    assert alerting.detect_format("https://example.com/hook") == "json"
    assert alerting.email_recipients("mailto:a@x.com;b@y.com") == ["a@x.com", "b@y.com"]
    for bad, fmt in (("ftp://x", "json"), ("mailto:nobody", "email")):
        try:
            alerting.validate_target(bad, fmt)
        except ValueError:
            continue
        raise AssertionError(f"{bad} accepted")


def test_every_channel_builds_its_vendor_shape():
    with tempfile.TemporaryDirectory() as tmp:
        ws, sid = _ws(tmp)
        scoped, scope = alerting.scope_items(_items(), ws, sid)
        from echowatch.web import views
        sit = views.situation(scoped, window="24h", now=NOW)
        shapes = {}
        for fmt in ("json", "slack", "feishu", "dingtalk", "wecom", "email"):
            rule = AlertRule(1, sid, payload_format=fmt, webhook_url="x")
            shapes[fmt] = alerting.build_payload(rule, scope, sit, "http://box", test=True)
        assert shapes["json"]["test"] is True and shapes["json"]["next_calls"]
        assert shapes["slack"]["text"].startswith("*[EchoWatch TEST]")
        assert shapes["feishu"]["msg_type"] == "text" and "EchoWatch TEST" in shapes["feishu"]["content"]["text"]
        assert shapes["dingtalk"]["msgtype"] == "markdown" and "EchoWatch" in shapes["dingtalk"]["markdown"]["title"]
        assert shapes["wecom"]["msgtype"] == "markdown" and "http://box/alerts" in shapes["wecom"]["markdown"]["content"]
        assert "Acme" in shapes["email"]["subject"] and shapes["email"]["text"]
        ws.close()


def test_vendor_rejection_in_a_200_body_is_a_failure():
    rule = AlertRule(1, None, payload_format="feishu", webhook_url="https://open.feishu.cn/hook")
    ok, detail = alerting.dispatch(rule, {}, post=_Post(200, json.dumps({"code": 19021, "msg": "sign match fail"})))
    assert not ok and "19021" in detail
    ok, _ = alerting.dispatch(rule, {}, post=_Post(200, json.dumps({"code": 0, "msg": "success"})))
    assert ok
    wecom = AlertRule(1, None, payload_format="wecom", webhook_url="https://qyapi.weixin.qq.com/x")
    ok, detail = alerting.dispatch(wecom, {}, post=_Post(200, json.dumps({"errcode": 93000, "errmsg": "invalid"})))
    assert not ok and "93000" in detail
    # plain JSON webhooks: the body is not interpreted
    ok, _ = alerting.dispatch(AlertRule(1, None, webhook_url="https://x"), {}, post=_Post(200, '{"code": 5}'))
    assert ok


def test_signing_secrets():
    url, body = alerting._sign("dingtalk", "https://oapi.dingtalk.com/robot/send?access_token=t", {"a": 1},
                               "SECabc", now=1_700_000_000)
    q = parse_qs(urlsplit(url).query)
    assert q["timestamp"] == ["1700000000000"] and q["sign"][0] and body == {"a": 1}
    url, body = alerting._sign("feishu", "https://open.feishu.cn/x", {"msg_type": "text"}, "s", now=1_700_000_000)
    assert url == "https://open.feishu.cn/x" and body["timestamp"] == "1700000000" and body["sign"]
    assert alerting._sign("feishu", "u", {"k": 1}, "") == ("u", {"k": 1})


def test_email_channel_uses_smtp_sender():
    sent = []
    rule = AlertRule(1, None, payload_format="email", webhook_url="mailto:ops@example.com")
    ok, detail = alerting.dispatch(rule, {"subject": "s", "text": "t"},
                                   send_email=lambda target, payload: sent.append(target) or "sent to 1")
    assert ok and sent == ["mailto:ops@example.com"] and detail == "sent to 1"
    saved = os.environ.pop("ECHOWATCH_SMTP_HOST", None)
    try:
        ok, detail = alerting.dispatch(rule, {"subject": "s", "text": "t"})
        assert not ok and "ECHOWATCH_SMTP_HOST" in detail
    finally:
        if saved is not None:
            os.environ["ECHOWATCH_SMTP_HOST"] = saved


def test_send_test_ignores_level_and_logs_the_result():
    with tempfile.TemporaryDirectory() as tmp:
        ws, sid = _ws(tmp)
        rule = ws.save_alert_rule(AlertRule(None, sid, min_level="alert", payload_format="wecom",
                                            webhook_url="https://qyapi.weixin.qq.com/x"))
        post = _Post(200, '{"errcode": 0}')
        out = alerting.send_test(_items(0), ws, rule.id, now=NOW, post=post)
        assert out.outcome == "test_ok" and len(post.calls) == 1
        assert ws.alert_log(1)[0]["outcome"] == "test_ok"
        # a test never counts as a delivery for dedupe
        assert ws.last_delivered(rule.id) is None
        ws.close()


def test_dashboard_save_and_test_actions():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")
        Store(db).close()
        ws, sid = _ws(tmp)
        ws.close()
        target = actions.save_alert_rule(db, {"subscription_id": str(sid), "min_level": "watch",
                                              "webhook_url": "https://oapi.dingtalk.com/robot/send?access_token=t",
                                              "payload_format": "auto", "secret": "SECx"})
        assert "saved" in target
        ws = Workspace(db)
        rule = ws.alert_rules()[0]
        assert rule.payload_format == "dingtalk" and rule.secret == "SECx"
        ws.close()
        post = _Post(200, '{"errcode": 0, "errmsg": "ok"}')
        assert "test%20sent" in actions.test_alert_rule(db, {"id": str(rule.id)}, post=post).replace("+", "%20")
        assert "sign=" in post.calls[0][0]
        bad = actions.test_alert_rule(db, {"id": str(rule.id)}, post=_Post(200, '{"errcode": 310000}'))
        assert "error" in bad and "310000" in bad
        assert "secret" not in actions.audit_detail({"secret": "SECx", "min_level": "watch"})


# ---- schema migration ---------------------------------------------------------

def test_v02_alert_rules_table_is_migrated_in_place():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "old.db")
        conn = sqlite3.connect(db)
        conn.executescript("""
            CREATE TABLE alert_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT, subscription_id INTEGER,
                min_level TEXT NOT NULL DEFAULT 'elevated' CHECK (min_level IN ('watch', 'elevated', 'alert')),
                webhook_url TEXT NOT NULL DEFAULT '',
                payload_format TEXT NOT NULL DEFAULT 'json' CHECK (payload_format IN ('json', 'slack')),
                quiet_start INTEGER, quiet_end INTEGER, weekend_mute INTEGER NOT NULL DEFAULT 0,
                tz_offset_hours REAL NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL);
            INSERT INTO alert_rules (min_level, webhook_url, payload_format, updated_at)
            VALUES ('watch', 'https://hooks.slack.com/services/x', 'slack', '2026-10-01');
        """)
        conn.commit()
        conn.close()
        ws = Workspace(db)
        (old,) = ws.alert_rules()
        assert old.payload_format == "slack" and old.min_level == "watch" and old.secret == ""
        ws.save_alert_rule(AlertRule(None, None, webhook_url="https://open.feishu.cn/x", payload_format="feishu"))
        assert [r.payload_format for r in ws.alert_rules()] == ["slack", "feishu"]
        ws.close()
        Workspace(db).close()  # second open: nothing left to migrate


# ---- time zone, paging, briefs --------------------------------------------------

def test_display_time_zone():
    sh = pages.resolve_tz("Asia/Shanghai")
    assert pages._when(sh)("2026-10-21T16:30:00+00:00") == "2026-10-22 00:30"
    assert pages._when(sh)(datetime(2026, 10, 21, 16, 30)) == "2026-10-22 00:30"  # naive = UTC
    assert pages._when(sh)(None) == "—"
    assert pages.tz_label(sh) == "UTC+8" and pages.tz_label(pages.resolve_tz("UTC")) == "UTC"
    assert pages.resolve_tz("Not/AZone") is timezone.utc
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")
        Store(db).close()
        assert "error" in actions.save_display(db, {"display_tz": "../../etc/passwd"})
        assert "saved" in actions.save_display(db, {"display_tz": "Asia/Shanghai"})
        ctx = pages.settings_page(db)
        assert ctx["tz_label"] == "UTC+8" and ctx["stamp"].endswith("UTC+8")


def test_mentions_are_paged():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")
        store = Store(db)
        now = datetime.now(timezone.utc)
        for k in range(130):
            store.insert(Item("hn", f"m{k}", f"acme note number {k} unique words {k * 7}",
                              f"https://x/m{k}", published_at=now - timedelta(minutes=k)))
        store.close()
        first = pages.mentions_page(db)
        assert first["shown"] == 130 and len(first["rows"]) == 100 and first["pages"] == 2
        assert first["next_url"].endswith("page=2") and not first["prev_url"]
        second = pages.mentions_page(db, page="2")
        assert len(second["rows"]) == 30 and second["first"] == 101 and second["last"] == 130
        assert pages.mentions_page(db, page="99")["page_no"] == 2  # clamped, never empty
        assert pages.mentions_page(db, page="x")["page_no"] == 1


def test_brief_file_lookup_refuses_paths():
    from echowatch.web import app as web

    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")
        folder = web.briefs_dir_for(db)
        folder.mkdir(parents=True)
        (folder / "brief-acme.html").write_text("<h1>ok</h1>", encoding="utf-8")
        (Path(tmp) / "secret.md").write_text("no", encoding="utf-8")
        assert web.brief_file(db, "brief-acme.html") is not None
        for bad in ("../secret.md", "..\\secret.md", ".hidden.md", "brief-acme.txt", "", "missing.md"):
            assert web.brief_file(db, bad) is None, bad


# ---- HTTP: demo mode and brief route ----------------------------------------------

def _request(app, method: str, path: str, headers: dict | None = None, body: bytes = b"") -> tuple[int, dict, bytes]:
    """Drive one request through the ASGI app (no httpx needed)."""
    raw_path, _, query = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
             "scheme": "http", "path": raw_path, "raw_path": raw_path.encode(), "query_string": query.encode(),
             "root_path": "", "server": ("testserver", 80), "client": ("10.0.0.1", 1234),
             "headers": [(k.lower().encode(), v.encode()) for k, v in {"host": "testserver", **(headers or {})}.items()]}
    sent = {"status": 0, "headers": {}, "body": b""}
    chunks = [{"type": "http.request", "body": body, "more_body": False}]

    async def receive():
        return chunks.pop(0) if chunks else {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.start":
            sent["status"] = message["status"]
            sent["headers"] = {k.decode(): v.decode() for k, v in message.get("headers", [])}
        elif message["type"] == "http.response.body":
            sent["body"] += message.get("body", b"")

    asyncio.run(app(scope, receive, send))
    return sent["status"], sent["headers"], sent["body"]


def _app(db: str):
    try:
        from echowatch.web.app import create_app
        return create_app(db)
    except (ImportError, RuntimeError):  # pragma: no cover - web group not installed
        return None


def test_brief_route_serves_inline_and_download():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")
        Store(db).close()
        from echowatch.web.app import briefs_dir_for
        briefs_dir_for(db).mkdir(parents=True)
        (briefs_dir_for(db) / "brief-acme-7d.md").write_text("# Acme", encoding="utf-8")
        app = _app(db)
        if app is None:
            return
        status, headers, body = _request(app, "GET", "/briefs/file/brief-acme-7d.md")
        assert status == 200 and body == b"# Acme" and headers["content-disposition"].startswith("inline")
        assert "default-src 'none'" in headers["content-security-policy"]
        status, headers, _ = _request(app, "GET", "/briefs/file/brief-acme-7d.md?download=1")
        assert headers["content-disposition"].startswith("attachment")
        assert _request(app, "GET", "/briefs/file/..%2Fa.db")[0] == 404
        page = pages.briefs_page(db)
        assert page["briefs"][0]["name"] == "brief-acme-7d.md"


def test_public_demo_is_read_only_pseudonymous_and_throttled():
    from echowatch.web import app as web

    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")
        store = Store(db)
        # mentions_page reads the real clock: re-anchor the pinned-date seed
        # items to it, keeping their relative spacing.
        from dataclasses import replace

        shift = datetime.now(timezone.utc) - NOW
        for it in _items():
            store.insert(replace(it, published_at=it.published_at + shift))
        store.close()
        os.environ["ECHOWATCH_DEMO"] = "1"
        try:
            assert pages.demo_mode()
            authors = {r["author"] for r in pages.mentions_page(db)["rows"]}
            assert authors and all(a.startswith("user-") for a in authors)
            assert "bob" not in pages.mentions_csv(db)
            app = _app(db)
            if app is None:
                return
            status, headers, body = _request(app, "GET", "/")
            assert status == 200 and "demo-bar" in body.decode()
            status, headers, _ = _request(app, "POST", "/subscriptions/save",
                                          {"referer": "http://testserver/subscriptions"}, b"name=x&any_terms=y")
            assert status == 303 and headers["location"].startswith("/subscriptions?msg=demo")
            ws = Workspace(db)
            assert ws.subscriptions() == []
            ws.close()
            # the refusal is shown, translated, on the page it redirects to
            body = _request(app, "GET", headers["location"])[2].decode()
            assert "这是公开演示站" in body and 'class="flash' in body
            body = _request(app, "GET", "/settings?msg=error%3A+boom&lang=en")[2].decode()
            assert 'flash err' in body and "error: boom" in body
            assert _request(app, "GET", "/backup.db")[0] == 403
            assert _request(app, "GET", "/api/mentions")[0] == 403
            assert _request(app, "GET", "/api/receipt")[0] == 200
            assert _request(app, "GET", "/api/docs")[0] == 200
            assert _request(app, "GET", "/api/v1/openapi.json")[0] == 200
            assert _request(app, "GET", "/api/v1/mentions")[0] == 403
            assert _request(app, "PATCH", "/api/v1/mentions/hn:1", {}, b'{"status": "done"}')[0] == 303
        finally:
            del os.environ["ECHOWATCH_DEMO"]
        limiter = web.RateLimiter(3)
        assert all(limiter.allow("a", now=100.0 + k) for k in range(3))
        assert not limiter.allow("a", now=103.0) and limiter.allow("b", now=103.0)
        assert limiter.allow("a", now=161.0)  # window slid past the first hit
        # the trusted entry is the one the proxy appended (last), never what the client typed (first)
        assert web.client_key({"x-forwarded-for": "1.2.3.4, 10.0.0.1"}, "10.0.0.1", hops=1) == "10.0.0.1"
        assert web.client_key({"x-forwarded-for": "spoofed"}, "10.0.0.1", hops=0) == "10.0.0.1"


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_customer_ops: {len(tests)}/{len(tests)} PASS")
