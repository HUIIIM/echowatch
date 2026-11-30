"""Hardening round (independent assessment 2026-10-26, issues #38 and #39):
egress guard, Host check in open mode, proxy-aware rate-limit keys, masked
secrets for non-admins, CSP, honest health and error pages, safe hrefs,
spreadsheet-safe CSV, schema versioning, bounded story clustering.

Run with pytest, or directly: python tests/test_hardening.py
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest  # noqa: E402

from echowatch import netguard  # noqa: E402
from echowatch.models import Item  # noqa: E402
from echowatch.store import Store  # noqa: E402
from echowatch.web import app as web  # noqa: E402
from echowatch.web import pages, views  # noqa: E402
from echowatch.web.api_v1 import mask_destination  # noqa: E402
from echowatch.workspace import SCHEMA_VERSION, AlertRule, Subscription, Workspace, schema_version  # noqa: E402

NOW = datetime(2026, 10, 26, 12, 0, tzinfo=timezone.utc)


def _request(app, method: str, path: str, headers: dict | None = None, body: bytes = b"",
             host: str = "127.0.0.1:8321") -> tuple[int, dict, bytes]:
    raw_path, _, query = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
             "scheme": "http", "path": raw_path, "raw_path": raw_path.encode(), "query_string": query.encode(),
             "root_path": "", "server": ("127.0.0.1", 8321), "client": ("10.0.0.1", 1234),
             "headers": [(k.lower().encode(), v.encode()) for k, v in {"host": host, **(headers or {})}.items()]}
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


def _item(n: int, author: str = "", url: str = "", title: str = "", when: datetime | None = None) -> Item:
    return Item(source="hn", external_id=str(n), title=title or f"Acme story {n} about the launch",
                url=url or f"https://example.com/{n}", author=author, text="Acme launch text " * 5,
                published_at=when or (NOW - timedelta(hours=n)), raw={})


def _seed(db: str, n: int = 8) -> None:
    store = Store(db)
    for k in range(n):
        store.insert(_item(k))
    store.close()


def _app(db: str, **kwargs):
    pytest.importorskip("fastapi")
    pytest.importorskip("jinja2")
    return web.create_app(db, **kwargs)


# ---- egress guard ----------------------------------------------------------

def test_netguard_blocks_local_and_private_targets(monkeypatch):
    monkeypatch.delenv("ECHOWATCH_ALLOW_PRIVATE_URLS", raising=False)
    for bad in ("http://127.0.0.1:9901/internal", "http://localhost/", "http://169.254.169.254/latest/meta-data/",
                "http://10.1.2.3/", "http://192.168.1.1/", "http://[::1]/", "http://0.0.0.0/", "ftp://example.com/x",
                "http://[::ffff:127.0.0.1]/"):
        with pytest.raises(netguard.BlockedURL):
            netguard.check_url(bad)
    netguard.check_url("https://hooks.slack.invalid/services/x")  # unresolvable name: let the connection fail itself
    netguard.check_url("http://93.184.216.34/")  # a public literal address
    monkeypatch.setenv("ECHOWATCH_ALLOW_PRIVATE_URLS", "1")
    netguard.check_url("http://127.0.0.1:9901/internal")  # explicit opt-in for LAN webhooks


def test_alert_rule_with_local_destination_is_refused(monkeypatch):
    monkeypatch.delenv("ECHOWATCH_ALLOW_PRIVATE_URLS", raising=False)
    from echowatch import alerting

    for bad in ("http://127.0.0.1:9/hook", "http://169.254.169.254/latest/meta-data/"):
        with pytest.raises(ValueError):
            alerting.validate_target(bad, "json")
    alerting.validate_target("https://hooks.slack.invalid/services/T/B/x", "slack")


def test_redirect_to_private_address_is_blocked():
    handler = netguard._GuardedRedirects()
    with pytest.raises(netguard.BlockedURL):
        handler.redirect_request(None, None, 302, "Found", {}, "http://127.0.0.1:8321/backup.db")


# ---- host check, proxy hops ----------------------------------------------------

def test_open_mode_rejects_unexpected_host_only_when_hosts_are_given():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        _seed(db)
        app = _app(db, allowed_hosts=["127.0.0.1"])
        assert _request(app, "GET", "/healthz", host="evil.example:8321")[0] == 200  # probes stay public
        status, _, body = _request(app, "GET", "/api/overview", host="evil.example:8321")
        assert status == 400 and b"ECHOWATCH_ALLOWED_HOSTS" in body
        assert _request(app, "POST", "/mutes/add", {"content-type": "application/x-www-form-urlencoded"},
                        b"kind=term&value=rebind", host="evil.example:8321")[0] == 400
        assert _request(app, "GET", "/api/overview", host="127.0.0.1:8321")[0] == 200
        assert _request(app, "GET", "/api/overview", host="localhost")[0] == 200
        ws = Workspace(db)
        assert not any(m["value"] == "rebind" for m in ws.mute_rows())
        ws.close()
        # Without a host list (tests, embedders) the check is off.
        assert _request(_app(db), "GET", "/api/overview", host="testserver")[0] == 200


def test_allowed_hosts_env_and_wildcard(monkeypatch):
    monkeypatch.setenv("ECHOWATCH_ALLOWED_HOSTS", "echo.internal, Dash.Example")
    allowed = web.allowed_host_names(["10.0.0.5"])
    assert web.host_allowed("echo.internal:8321", allowed) and web.host_allowed("dash.example", allowed)
    assert web.host_allowed("10.0.0.5:8321", allowed) and not web.host_allowed("evil.example", allowed)
    assert web.host_allowed("anything", web.allowed_host_names(["0.0.0.0"]))


def test_client_key_uses_the_proxy_appended_hop():
    headers = {"x-forwarded-for": "6.6.6.6, 203.0.113.9"}  # client lied, proxy appended the truth
    assert web.client_key(headers, "10.0.0.1", hops=1) == "203.0.113.9"
    assert web.client_key(headers, "10.0.0.1", hops=0) == "10.0.0.1"
    assert web.client_key({}, "10.0.0.1", hops=1) == "10.0.0.1"
    assert web.client_key({"x-forwarded-for": "6.6.6.6"}, "10.0.0.1", hops=2) == "10.0.0.1"


# ---- secrets below admin -------------------------------------------------------

def test_mask_destination():
    assert mask_destination("https://hooks.slack.com/services/T000/B000/SECRET") == "https://hooks.slack.com/…"
    assert mask_destination("mailto:ops@acme.com,risk@acme.com") == "mailto:…@acme.com"
    assert mask_destination("") == ""


def test_viewer_cannot_read_webhook_urls_or_audit_but_admin_can():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        _seed(db)
        ws = Workspace(db)
        sub = ws.save_subscription(Subscription(id=None, name="Acme", any_terms=["Acme"]))
        ws.save_alert_rule(AlertRule(id=None, subscription_id=sub.id, min_level="watch",
                                     webhook_url="https://hooks.slack.invalid/services/T000/B000/SECRET",
                                     payload_format="slack"))
        acc = ws.accounts()
        acc.create("admin@example.com", "admin-password-1", role="admin")
        acc.create("view@example.com", "viewer-password-1", role="viewer")
        admin_tok, _ = acc.create_token(1, "a", scope="write")
        view_tok, _ = acc.create_token(2, "v", scope="read")
        ws.close()
        app = _app(db)
        status, _, body = _request(app, "GET", "/api/v1/alerts/rules", {"authorization": f"Bearer {view_tok}"})
        assert status == 200
        assert b"SECRET" not in body and b"hooks.slack.invalid" in body
        status, _, body = _request(app, "GET", "/api/v1/alerts/rules", {"authorization": f"Bearer {admin_tok}"})
        assert status == 200 and b"SECRET" in body
        assert _request(app, "GET", "/api/v1/audit", {"authorization": f"Bearer {view_tok}"})[0] == 403
        assert _request(app, "GET", "/api/v1/audit", {"authorization": f"Bearer {admin_tok}"})[0] == 200
        status, _, body = _request(app, "GET", "/api/settings", {"authorization": f"Bearer {view_tok}"})
        assert status == 200 and tmp.encode() not in body  # no server path for a viewer
        page = _request(app, "GET", "/settings?lang=en", {"authorization": f"Bearer {view_tok}"})[2].decode()
        assert tmp not in page


def test_failed_login_does_not_record_the_typed_email_field():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        ws = Workspace(db)
        ws.accounts().create("ops@example.com", "correct-horse-1", role="admin")
        ws.close()
        app = _app(db)
        form = {"content-type": "application/x-www-form-urlencoded"}
        _request(app, "POST", "/login", form, b"email=my-secret-password&password=x")
        _request(app, "POST", "/login", form, b"email=ops%40example.com&password=wrong-wrong-1")
        ws = Workspace(db)
        actors = [a["actor"] for a in ws.audit_log(10) if a["action"] == "login"]
        ws.close()
        assert "my-secret-password" not in actors and "unknown email" in actors and "ops@example.com" in actors


# ---- headers, health, errors ----------------------------------------------------

def test_csp_request_id_and_honest_health():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        _seed(db)
        app = _app(db)
        status, headers, _ = _request(app, "GET", "/?lang=en")
        assert status == 200
        assert "script-src 'self'" in headers["content-security-policy"] and "frame-ancestors 'none'" in headers[
            "content-security-policy"]
        assert headers["x-request-id"]
        assert _request(app, "GET", "/", {"x-request-id": "abc-123"})[1]["x-request-id"] == "abc-123"
        status, _, body = _request(app, "GET", "/healthz")
        assert status == 200 and json.loads(body)["items"] == 8
        status, _, body = _request(app, "GET", "/no-such-page?lang=en")
        assert status == 404 and b"Page not found" in body
        Path(db).write_bytes(b"garbage garbage garbage garbage")
        status, _, body = _request(app, "GET", "/healthz")
        assert status == 503 and json.loads(body)["status"] == "unavailable"
        status, _, body = _request(app, "GET", "/?lang=en")
        assert status == 503 and b"Database unavailable" in body and b"Internal Server Error" not in body
        status, _, body = _request(app, "GET", "/api/overview")
        assert status == 503 and json.loads(body)["error"]["code"] == "unavailable"


def test_templates_carry_no_inline_scripts_or_handlers():
    import re

    for tpl in Path(web.TEMPLATES_DIR).glob("*.html"):
        text = tpl.read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)", text), tpl.name
        assert not re.search(r"\son(click|submit|change|load)=", text), tpl.name


# ---- untrusted content on the way out -------------------------------------------

def test_safe_url_filter_drops_javascript_links():
    assert web.safe_url("javascript:alert(1)") == ""
    assert web.safe_url("data:text/html,x") == ""
    assert web.safe_url(" https://example.com/a?b=1 ") == "https://example.com/a?b=1"
    assert web.safe_url('https://example.com/"onmouseover="x') == ""
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        store = Store(db)
        store.insert(_item(1, url="javascript:alert(document.cookie)", title="Evil link row",
                           when=datetime.now(timezone.utc) - timedelta(hours=1)))
        store.close()
        app = _app(db)
        page = _request(app, "GET", "/mentions?lang=en")[2].decode()
        assert "Evil link row" in page and "javascript:" not in page
        page = _request(app, "GET", "/mention?key=hn:1&lang=en")[2].decode()
        assert "javascript:" not in page


def test_csv_export_is_spreadsheet_safe():
    assert pages.csv_cell('=HYPERLINK("http://evil")') == "'=HYPERLINK(\"http://evil\")"
    assert pages.csv_cell("+1 234") == "'+1 234" and pages.csv_cell("plain") == "plain" and pages.csv_cell(None) == ""
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        store = Store(db)
        store.insert(_item(1, author='=HYPERLINK("http://evil")', title="Formula row",
                           when=datetime.now(timezone.utc) - timedelta(hours=1)))
        store.close()
        text = pages.mentions_csv(db)
        assert "'=HYPERLINK" in text and ',=HYPERLINK' not in text


def test_demo_hides_links_that_name_the_author(monkeypatch):
    monkeypatch.setenv("ECHOWATCH_DEMO", "1")
    item = _item(1, author="capital.bsky.social", url="https://bsky.app/profile/capital.bsky.social/post/3k")
    shown = pages.demo_item(item)
    assert shown.author.startswith("user-") and shown.url == ""
    other = pages.demo_item(_item(2, author="someone", url="https://example.com/article"))
    assert other.url == "https://example.com/article"
    short = pages.demo_item(_item(3, author="a", url="https://example.com/a-long-article"))
    assert short.url == "https://example.com/a-long-article"


# ---- storage ----------------------------------------------------------------------

def test_schema_version_is_recorded_and_migrations_run_once():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        conn = sqlite3.connect(db)
        conn.executescript("""
            CREATE TABLE alert_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT, subscription_id INTEGER,
                min_level TEXT NOT NULL DEFAULT 'elevated',
                webhook_url TEXT NOT NULL DEFAULT '',
                payload_format TEXT NOT NULL DEFAULT 'json' CHECK (payload_format IN ('json', 'slack')),
                quiet_start INTEGER, quiet_end INTEGER, weekend_mute INTEGER NOT NULL DEFAULT 0,
                tz_offset_hours REAL NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL);
            INSERT INTO alert_rules (subscription_id, webhook_url, updated_at) VALUES (NULL, 'https://x.invalid/h', 'now');
        """)
        conn.commit()
        assert schema_version(conn) == 0
        conn.close()
        ws = Workspace(db)
        assert schema_version(ws.conn) == SCHEMA_VERSION
        rules = ws.alert_rules()
        assert len(rules) == 1 and rules[0].secret == "" and rules[0].webhook_url == "https://x.invalid/h"
        ws.save_alert_rule(AlertRule(id=None, subscription_id=None, webhook_url="https://open.feishu.invalid/h",
                                     payload_format="feishu"))  # the old CHECK would have refused this
        ws.close()
        ws = Workspace(db)  # reopening applies nothing twice
        assert schema_version(ws.conn) == SCHEMA_VERSION and len(ws.alert_rules()) == 2
        assert ws.conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        ws.close()


# ---- bounded work -----------------------------------------------------------------

def test_story_clustering_is_capped_and_cached():
    items = [_item(k, title=f"Acme story number {k} about the launch event", when=NOW - timedelta(minutes=k))
             for k in range(views.STORY_LIMIT + 50)]
    views._STORY_CACHE.clear()
    sit = views.situation(items, window="7d", now=NOW)
    assert sit.stories_from == (views.STORY_LIMIT, views.STORY_LIMIT + 50)
    assert len(views._STORY_CACHE) == 1
    views.situation(items, window="7d", now=NOW)
    assert len(views._STORY_CACHE) == 1  # same mentions: served from the cache
    small = views.situation(items[:10], window="7d", now=NOW)
    assert small.stories_from is None


def test_serve_refuses_open_bind_without_sign_in(monkeypatch):
    pytest.importorskip("fastapi")
    monkeypatch.delenv("ECHOWATCH_PASSWORD", raising=False)
    monkeypatch.delenv("ECHOWATCH_ALLOW_OPEN_BIND", raising=False)
    monkeypatch.delenv("ECHOWATCH_DEMO", raising=False)
    monkeypatch.delenv("ECHOWATCH_SANDBOX", raising=False)
    with tempfile.TemporaryDirectory() as tmp:
        with pytest.raises(SystemExit):
            web.run(host="0.0.0.0", port=0, db_path=str(Path(tmp) / "t.db"))


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))


def test_every_static_file_ships_in_the_package():
    """A static asset the templates load but package-data leaves out works from a checkout and 404s in Docker."""
    import fnmatch
    import re
    import tomllib

    root = Path(__file__).resolve().parents[1]
    globs = tomllib.loads((root / "pyproject.toml").read_text())["tool"]["setuptools"]["package-data"]["echowatch.web"]
    web_dir = root / "src" / "echowatch" / "web"
    referenced = set()
    for tpl in (web_dir / "templates").glob("*.html"):
        referenced.update(re.findall(r"/static/([\w./-]+)", tpl.read_text(encoding="utf-8")))
    assert referenced, "templates should load at least one static file"
    for name in sorted(referenced):
        assert (web_dir / "static" / name).is_file(), name
        assert any(fnmatch.fnmatch(f"static/{name}", g) for g in globs), f"static/{name} missing from package-data"
