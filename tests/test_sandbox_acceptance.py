"""EchoWatch public-sandbox acceptance tests (gap coverage, 2026-12-10).

Complements, and does not replace, the repo's tests/test_sandbox.py (6 tests).
Run against a checkout you have decided to trust:

    ECHOWATCH_REPO=/path/to/echowatch python3 -m pytest -q \
        test_sandbox_acceptance.py

Network discipline
------------------
* The ASGI app is driven in-process; no server is started.
* `collect.resolve_collector` is replaced by a counting in-memory stub, so
  /live/search never resolves a real HN / Bluesky / Google News collector.
* An autouse fixture also makes socket connect/create_connection raise, so
  any code path that tries real egress fails the test instead of silently
  reaching the internet.  (asyncio's socketpair self-pipe is untouched.)

Semantics pinned here, read from HUIIIM/echowatch main
5c23573ad4c12aadd829eddfee86358234faefe0 (2026-12-07):

* Box quota: actions.LIVE_QUOTA = 3, debited in the box DB *before* the
  fetch.  A box-quota refusal still consumed one per-IP attempt, because
  app.demo_gate charges the shared limiter before the action runs.
* Per-IP quota: app.LIVE_SEARCH_PER_HOUR = 6 attempts/hour, one in-memory
  limiter per process, shared by every box.  Hence: exactly one worker
  process in deployment, or every cap multiplies.
* SANDBOX_CLOSED is checked only for non-GET/HEAD.  DEMO_CLOSED
  (/backup.db, /api/) is 403 on GET and 303-to-sandbox-message on writes.
  DEMO_OPEN (/api/receipt, /api/docs, /api/v1/openapi.json) stays readable.
* A full box count evicts the oldest box; it is NOT a 503.  503 is only
  "copy failed, freed the older half, copy failed again".
* Identity tables are `users` / `api_tokens` (accounts.py), not
  `accounts` / `tokens`.
"""

from __future__ import annotations

import asyncio
import errno
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

# Hard dependency gate: the repo sandbox tests return silently when the web
# group is missing, so a missing group must fail this suite at import time,
# never green it.
for _dep in ("fastapi", "jinja2", "uvicorn"):
    __import__(_dep)

REPO = os.environ.get("ECHOWATCH_REPO", "") or str(Path(__file__).resolve().parents[1])
if not REPO or not (Path(REPO) / "src" / "echowatch").is_dir():
    raise RuntimeError(
        "Set ECHOWATCH_REPO to an echowatch checkout (the directory holding "
        "src/echowatch). Refusing to guess which copy of the code is under test."
    )
REPO = Path(REPO).resolve()
sys.path.insert(0, str(REPO / "src"))

from echowatch import collect  # noqa: E402
from echowatch.models import Item  # noqa: E402
from echowatch.store import Store  # noqa: E402
from echowatch.web import app as web  # noqa: E402
from echowatch.web.sandbox import PRISTINE, SandboxDispatcher  # noqa: E402

SEED_ITEMS = 12
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)

#: The nine SANDBOX_CLOSED prefixes, each with a concrete route under it.
#: /sources/schedule is the one the repo's own test does not exercise.
CLOSED_ROUTES = [
    ("/users/", "/users/save"),
    ("/users/", "/users/update"),
    ("/tokens/", "/tokens/create"),
    ("/tokens/", "/tokens/revoke"),
    ("/sources/collect", "/sources/collect"),
    ("/sources/schedule", "/sources/schedule"),
    ("/alerts/check", "/alerts/check"),
    ("/alerts/rules/test", "/alerts/rules/test"),
    ("/ai/run", "/ai/run"),
    ("/import", "/import"),
    ("/retention/prune", "/retention/prune"),
]


# --------------------------------------------------------------------------- #
# fixtures / helpers
# --------------------------------------------------------------------------- #
@pytest.fixture(autouse=True)
def no_real_egress(monkeypatch):
    """Zero real traffic: any connect attempt is a test failure, loudly."""

    def blocked(*args, **kwargs):  # pragma: no cover - only on regression
        raise AssertionError(f"real network egress attempted: {args!r}")

    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)


@pytest.fixture(autouse=True)
def sandbox_env(monkeypatch):
    monkeypatch.setenv("ECHOWATCH_SANDBOX", "1")
    monkeypatch.setenv("ECHOWATCH_PROXY_HOPS", "1")
    for name in (
        "ECHOWATCH_DEMO", "ECHOWATCH_LLM_API_KEY", "ECHOWATCH_PASSWORD",
        "ECHOWATCH_MCP_TOKEN", "ECHOWATCH_SNAPSHOT_TOKEN",
        "ECHOWATCH_SANDBOX_DISK_MB", "ECHOWATCH_ALLOW_PRIVATE_URLS",
    ):
        monkeypatch.delenv(name, raising=False)
    # create_app() captures _LIVE_LIMITER at build time, so the shared limiter
    # must be reset before the first box (or the pristine copy) is created.
    monkeypatch.setattr(web, "_LIVE_LIMITER", web.RateLimiter(web.LIVE_SEARCH_PER_HOUR, window=3600))


class OutboundStub:
    """Counting stand-in for every live collector. `calls` is the evidence."""

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self._lock = threading.Lock()

    def resolve(self, source, config_dir):
        stub = self

        class Fake:
            def fetch(self, keyword, since=None):
                with stub._lock:
                    stub.calls.append((source, keyword))
                    n = len(stub.calls)
                return [Item(
                    source=source, external_id=f"stub-{n}",
                    title=f"{keyword} stub result {n} from {source}",
                    url=f"https://example.invalid/{source}/{n}",
                    author=f"stub-author-{n}", text="",
                    published_at=datetime.now(timezone.utc),
                )]

        return Fake()


@pytest.fixture
def outbound(monkeypatch):
    stub = OutboundStub()
    monkeypatch.setattr(collect, "resolve_collector", stub.resolve)
    return stub


def make_snapshot(tmp: Path) -> Path:
    db = tmp / "snap" / "demo.db"
    db.parent.mkdir(parents=True)
    store = Store(str(db))
    for k in range(SEED_ITEMS):
        store.insert(Item(
            "hn", f"seed-{k}", f"acme synthetic update {k}",
            f"https://example.invalid/seed/{k}", author=f"seed-author-{k % 3}",
            published_at=NOW - timedelta(hours=k),
        ))
    store.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    store.close()
    return db


@pytest.fixture
def snapshot(tmp_path) -> Path:
    return make_snapshot(tmp_path)


def dispatcher(tmp_path: Path, snapshot: Path, **kw) -> SandboxDispatcher:
    return SandboxDispatcher(str(snapshot), str(tmp_path / "boxes"),
                             config_dir=str(REPO / "configs"), **kw)


def request(app, method: str, path: str, headers: dict | None = None,
            body: bytes = b"", client: str = "10.0.0.1"):
    """Drive one request through the ASGI app in-process (no sockets)."""
    raw_path, _, query = path.partition("?")
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": method, "scheme": "http", "path": raw_path,
        "raw_path": raw_path.encode(), "query_string": query.encode(),
        "root_path": "", "server": ("testserver", 80), "client": (client, 1234),
        "headers": [(k.lower().encode(), v.encode())
                    for k, v in {"host": "testserver", **(headers or {})}.items()],
    }
    sent = {"status": 0, "headers": {}, "body": b""}
    chunks = [{"type": "http.request", "body": body, "more_body": False}]

    async def receive():
        return chunks.pop(0) if chunks else {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.start":
            sent["status"] = message["status"]
            sent["headers"] = {k.decode().lower(): v.decode()
                               for k, v in message.get("headers", [])}
        elif message["type"] == "http.response.body":
            sent["body"] += message.get("body", b"")

    asyncio.run(app(scope, receive, send))
    return sent["status"], sent["headers"], sent["body"]


FORM = {"referer": "http://testserver/", "content-type": "application/x-www-form-urlencoded"}


def cookie_of(headers: dict) -> dict:
    return {"cookie": headers["set-cookie"].split(";")[0]}


def write_subscription(sb, name: str, cookie: dict | None = None, extra: dict | None = None):
    headers = {**FORM, **(cookie or {}), **(extra or {})}
    return request(sb, "POST", "/subscriptions/save", headers,
                   f"name={name}&any_terms={name.lower()}".encode())


def live(sb, cookie: dict | None = None, extra: dict | None = None, q: str = "zorblax"):
    headers = {**FORM, **(cookie or {}), **(extra or {})}
    return request(sb, "POST", "/live/search", headers, f"q={q}".encode())


def assert_done(resp):
    status, headers, _ = resp
    assert status == 303 and "live+search+done" in headers["location"], headers.get("location")


def assert_refused(resp):
    status, headers, _ = resp
    assert status == 303 and "limit+reached" in headers["location"], headers.get("location")


def spend_box(sb, outbound, n: int = 3, xff=None):
    """Run n successful live searches in one fresh box; return its cookie."""
    cookie = None
    for i in range(n):
        extra = {"x-forwarded-for": xff(i)} if xff else None
        resp = live(sb, cookie, extra)
        assert_done(resp)
        if cookie is None:
            cookie = cookie_of(resp[1])
    return cookie


# --------------------------------------------------------------------------- #
# 1. live search caps, with outbound-call deltas as the evidence
# --------------------------------------------------------------------------- #
def test_live_box_quota_fourth_refused_with_zero_outbound(tmp_path, snapshot, outbound):
    sb = dispatcher(tmp_path, snapshot)
    cookie = spend_box(sb, outbound, 3)
    assert len(outbound.calls) == 3 * len(collect.LIVE_SOURCES)
    assert {s for s, _ in outbound.calls} == set(collect.LIVE_SOURCES)

    before = len(outbound.calls)
    assert_refused(live(sb, cookie))          # 4th in this box
    assert len(outbound.calls) == before      # refusal cost zero egress
    assert_refused(live(sb, cookie))          # and it stays refused
    assert len(outbound.calls) == before


def test_live_ip_quota_seventh_attempt_refused_with_zero_outbound(tmp_path, snapshot, outbound):
    """6 clean successes (3+3 in two boxes), then a fresh box must not help."""
    sb = dispatcher(tmp_path, snapshot)
    spend_box(sb, outbound, 3)
    spend_box(sb, outbound, 3)
    assert len(outbound.calls) == 6 * len(collect.LIVE_SOURCES)

    before = len(outbound.calls)
    resp = live(sb)                            # 7th attempt, brand-new cookie
    assert_refused(resp)
    assert len(outbound.calls) == before
    # Note for operators: the dispatcher creates the box before demo_gate
    # refuses, so a refused first write still costs one box slot and one
    # BOXES_PER_HOUR token. Bounded by both caps; not an egress hole.
    assert len(sb.boxes) == 3


def test_live_box_refusal_still_consumes_an_ip_attempt(tmp_path, snapshot, outbound):
    """Pins current accounting so nobody budgets 6 successes per IP by mistake.

    demo_gate charges the shared limiter before actions.live_search checks
    the box quota: 3 successes + 1 box refusal leaves only 2 IP attempts.
    """
    sb = dispatcher(tmp_path, snapshot)
    cookie = spend_box(sb, outbound, 3)
    assert_refused(live(sb, cookie))           # IP attempt 4, no egress
    spend_box(sb, outbound, 2)                 # attempts 5 and 6
    before = len(outbound.calls)
    assert_refused(live(sb))                   # attempt 7
    assert len(outbound.calls) == before
    assert len(outbound.calls) == 5 * len(collect.LIVE_SOURCES)


# --------------------------------------------------------------------------- #
# 2. forged X-Forwarded-For
# --------------------------------------------------------------------------- #
def test_client_key_ignores_forged_left_hand_xff():
    real = "203.0.113.9"                       # what the one trusted proxy appended
    keys = {
        web.client_key({"x-forwarded-for": f"198.51.100.{i}, {real}"}, "127.0.0.1", hops=1)
        for i in range(20)
    }
    assert keys == {real}
    # Longer forged chains do not help either; only the rightmost entry counts.
    assert web.client_key(
        {"x-forwarded-for": f"1.1.1.1, 2.2.2.2, 3.3.3.3, {real}"}, "127.0.0.1", hops=1) == real
    # No proxy at all: hops=0 keys on the socket peer and ignores the header.
    assert web.client_key({"x-forwarded-for": "1.1.1.1"}, "192.0.2.7", hops=0) == "192.0.2.7"
    # Header absent / shorter than hops: fall back to the peer, never to a guess.
    assert web.client_key({}, "192.0.2.7", hops=1) == "192.0.2.7"
    assert web.client_key({"x-forwarded-for": real}, "192.0.2.7", hops=2) == "192.0.2.7"


def test_forged_xff_rotation_does_not_reset_the_live_cap(tmp_path, snapshot, outbound, monkeypatch):
    """End to end, PROXY_HOPS=1: rotate the spoofed left entry on every request."""
    monkeypatch.setenv("ECHOWATCH_PROXY_HOPS", "1")
    sb = dispatcher(tmp_path, snapshot)
    counter = iter(range(100))

    def xff(_i):
        return f"198.51.100.{next(counter)}, 203.0.113.9"

    spend_box(sb, outbound, 3, xff=xff)
    spend_box(sb, outbound, 3, xff=xff)
    before = len(outbound.calls)
    assert_refused(live(sb, extra={"x-forwarded-for": "198.51.100.250, 203.0.113.9"}))
    assert len(outbound.calls) == before


def test_deployment_warning_wrong_proxy_hops_hands_the_cap_to_the_visitor():
    """WARNING, asserted on purpose: this test passes by demonstrating the hole.

    If it ever fails, the code got safer -- update the deployment checklist
    instead of deleting the test.

    Two ways to get it wrong on 12-14:
    (a) hops set higher than the real chain (say 2 behind one tunnel): the
        key becomes the entry the visitor typed, so rotating it rotates
        every IP cap -- 10 boxes/hour, 6 live/hour, 120 requests/minute.
    (b) hops=1 with no proxy in front (app exposed directly): the visitor's
        own header is the rightmost entry. Direct exposure needs hops=0.
    Also run uvicorn with --no-proxy-headers: the app reads XFF itself, and
    uvicorn rewriting scope["client"] only muddies the peer fallback.
    """
    real = "203.0.113.9"
    too_many = {web.client_key({"x-forwarded-for": f"198.51.100.{i}, {real}"},
                               "127.0.0.1", hops=2) for i in range(5)}
    assert len(too_many) == 5 and real not in too_many          # (a) cap bypassed

    direct = {web.client_key({"x-forwarded-for": f"198.51.100.{i}"},
                             "192.0.2.7", hops=1) for i in range(5)}
    assert len(direct) == 5                                      # (b) cap bypassed


# --------------------------------------------------------------------------- #
# 3. the nine closed routes, /backup.db, /api
# --------------------------------------------------------------------------- #
def test_all_nine_closed_prefixes_refuse_every_write_method(tmp_path, snapshot, outbound):
    assert {p for p, _ in CLOSED_ROUTES} == set(web.SANDBOX_CLOSED), (
        "SANDBOX_CLOSED changed in the repo; re-derive this table before shipping")
    sb = dispatcher(tmp_path, snapshot)
    cookie = cookie_of(write_subscription(sb, "Mine")[1])
    box = cookie["cookie"].split("=", 1)[1]
    db = tmp_path / "boxes" / box / "echowatch.db"

    def counts():
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            return {t: (conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                        if t in tables else 0)
                    for t in ("items", "users", "api_tokens", "collection_runs")}
        finally:
            conn.close()

    before = counts()
    for _prefix, path in CLOSED_ROUTES:
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            status, headers, _ = request(sb, method, path, {**FORM, **cookie}, b"x=1")
            assert status == 303 and "sandbox" in headers["location"], (method, path, status)
        # Reads are not gated by SANDBOX_CLOSED; they are safe only because no
        # GET route exists under these prefixes. Pin that, so adding one is loud.
        status, _, _ = request(sb, "GET", path, cookie)
        assert status in (404, 405), (path, status)

    assert counts() == before                  # no accounts, tokens, imports, prunes, runs
    assert before["users"] == 0 and before["api_tokens"] == 0
    assert outbound.calls == []                # collect/ai/alert-test never reached a collector


def test_backup_and_raw_api_closed_but_documented_exceptions_open(tmp_path, snapshot):
    sb = dispatcher(tmp_path, snapshot)
    cookie = cookie_of(write_subscription(sb, "Mine")[1])
    for path in ("/backup.db", "/api/mentions", "/api/overview", "/api/settings",
                 "/api/events", "/api/briefs", "/api/v1/mentions"):
        assert request(sb, "GET", path, cookie)[0] == 403, path
        assert request(sb, "GET", path)[0] == 403, ("anonymous", path)
    # Writes take the sandbox branch first: 303 with the sandbox message, not 403.
    for path in ("/backup.db", "/api/v1/mentions"):
        status, headers, _ = request(sb, "POST", path, {**FORM, **cookie}, b"x=1")
        assert status == 303 and "sandbox" in headers["location"], path
    # The three deliberate read-only exceptions must keep working, or the
    # README/API reference is lying in the other direction.
    for path in web.DEMO_OPEN:
        assert request(sb, "GET", path, cookie)[0] == 200, path


def test_cross_site_form_post_refused(tmp_path, snapshot):
    sb = dispatcher(tmp_path, snapshot)
    status, _, _ = request(sb, "POST", "/subscriptions/save",
                           {"origin": "http://evil.example"}, b"name=x&any_terms=x")
    assert status == 403


# --------------------------------------------------------------------------- #
# 4. isolation
# --------------------------------------------------------------------------- #
def test_two_sessions_isolated_and_snapshot_byte_identical(tmp_path, snapshot, outbound):
    digest_before = hashlib.sha256(snapshot.read_bytes()).hexdigest()
    sb = dispatcher(tmp_path, snapshot)
    alice = cookie_of(write_subscription(sb, "Alicemarker")[1])
    bob = cookie_of(write_subscription(sb, "Bobmarker")[1])
    assert alice != bob and len(sb.boxes) == 2

    a_page = request(sb, "GET", "/subscriptions", alice)[2].decode()
    b_page = request(sb, "GET", "/subscriptions", bob)[2].decode()
    assert "Alicemarker" in a_page and "Bobmarker" not in a_page
    assert "Bobmarker" in b_page and "Alicemarker" not in b_page
    anon = request(sb, "GET", "/subscriptions")[2].decode()
    assert "Alicemarker" not in anon and "Bobmarker" not in anon

    assert_done(live(sb, alice, q="zorblax"))  # live results are box-private too
    assert "stub result" in request(sb, "GET", "/mentions?q=zorblax", alice)[2].decode()
    assert "stub result" not in request(sb, "GET", "/mentions?q=zorblax", bob)[2].decode()
    assert hashlib.sha256(snapshot.read_bytes()).hexdigest() == digest_before


# --------------------------------------------------------------------------- #
# 5. capacity: eviction is not 503; a full disk is
# --------------------------------------------------------------------------- #
def test_full_house_evicts_oldest_over_http_and_never_503(tmp_path, snapshot):
    sb = dispatcher(tmp_path, snapshot, max_boxes=2)
    assert sb.max_boxes == 2
    first = cookie_of(write_subscription(sb, "Firstmarker")[1])
    second = cookie_of(write_subscription(sb, "Secondmarker")[1])
    status, headers, _ = write_subscription(sb, "Thirdmarker")   # do not touch `first` first
    assert status == 303, "a full house must evict, not refuse"
    third = cookie_of(headers)

    first_id = first["cookie"].split("=", 1)[1]
    assert first_id not in sb.boxes and not (tmp_path / "boxes" / first_id).exists()
    assert len(sb.boxes) == 2
    assert "Thirdmarker" in request(sb, "GET", "/subscriptions", third)[2].decode()
    assert "Secondmarker" in request(sb, "GET", "/subscriptions", second)[2].decode()
    # The evicted visitor reads the pristine copy: their work is gone, the site is not.
    status, _, body = request(sb, "GET", "/subscriptions", first)
    assert status == 200 and "Firstmarker" not in body.decode()
    # Product meaning, stated once: enough distinct addresses can evict other
    # visitors (10 new boxes/hour/address is the only brake). Acceptable for a
    # public demo, and the reason the copy must never be sold as storage.


def test_disk_full_503_on_write_reads_and_healthz_stay_up(tmp_path, snapshot):
    sb = dispatcher(tmp_path, snapshot)
    assert request(sb, "GET", "/")[0] == 200          # pristine exists before the disk fills

    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(shutil, "copyfile", full)
        status, _, body = write_subscription(sb, "Nope")
        assert status == 503 and b"not saved" in body
        for path in ("/", "/healthz", "/version", "/mentions"):
            assert request(sb, "GET", path)[0] == 200, path
        assert [p.name for p in (tmp_path / "boxes").iterdir()] == [PRISTINE]
    assert write_subscription(sb, "Back")[0] == 303   # space back: copies work again


def test_request_rate_cap_120_per_minute(tmp_path, snapshot):
    sb = dispatcher(tmp_path, snapshot)
    codes = [request(sb, "GET", "/healthz")[0] for _ in range(web.DEMO_RATE_PER_MINUTE + 1)]
    assert codes[:-1] == [200] * web.DEMO_RATE_PER_MINUTE
    assert codes[-1] == 429
    # Caveat for the field checklist: this limiter lives on each box's app
    # instance (the pristine copy has its own), so it is per client *per box*,
    # not one global 120/minute. The egress and box caps are the real brakes.


# --------------------------------------------------------------------------- #
# 6. healthz
# --------------------------------------------------------------------------- #
def test_healthz_ok_counts_seed_and_costs_no_box(tmp_path, snapshot):
    sb = dispatcher(tmp_path, snapshot)
    for _ in range(5):                                  # probes never keep a cookie
        status, headers, body = request(sb, "GET", "/healthz")
        assert status == 200
        payload = json.loads(body)
        assert payload["status"] == "ok" and payload["items"] == SEED_ITEMS
        assert payload["version"]
    assert sb.boxes == {}                               # reading never copies
    assert request(sb, "GET", "/version")[0] == 200


# --------------------------------------------------------------------------- #
# 7. entrypoint hazard (static; the reason this package exists)
# --------------------------------------------------------------------------- #
def test_deployment_warning_echowatch_serve_is_not_the_sandbox():
    """WARNING, asserted on purpose.

    web.app.run() -- what `echowatch serve`, the Dockerfile CMD and
    deploy/demo-start.sh all end up calling -- builds ONE create_app() on ONE
    database and starts AutoScheduler unconditionally. ECHOWATCH_SANDBOX=1
    there only relaxes demo_gate to "writes allowed": every visitor would
    share, and vandalise, the same database, with no boxes, no box quota
    separation, and a scheduler that collects if the snapshot carries
    auto_collect=1 (demo-start.sh sets exactly that).

    SandboxDispatcher is wired up in exactly one place in the repo:
    api/index.py, the Vercel entrypoint. An EC2 container therefore needs its
    own entrypoint that serves SandboxDispatcher directly, one worker, no
    scheduler, no demo-start.sh. If this test fails because run() learned to
    dispatch, good: delete the warning and update the checklist.
    """
    source = (REPO / "src" / "echowatch" / "web" / "app.py").read_text(encoding="utf-8")
    run_body = source.split("\ndef run(", 1)[1]
    assert "SandboxDispatcher" not in run_body
    assert "AutoScheduler" in run_body and "scheduler.start()" in run_body
    assert "SandboxDispatcher" in (REPO / "api" / "index.py").read_text(encoding="utf-8")

if __name__ == "__main__":
    # Standalone runner (CI runs every tests/test_*.py directly): fixtures
    # need pytest, and a separate process also isolates the module-level
    # live-search limiter from tests/test_sandbox.py.
    raise SystemExit(pytest.main([__file__, "-q"]))
