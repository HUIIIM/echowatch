"""Web dashboard.

Display surface 1 of 2 - the interactive one. (Surface 2 is the
periodic brief rendered by report/weekly.py; both read the same
store/search/analysis layers.)

Stack choice: FastAPI + Jinja2, served by uvicorn, as an *optional*
dependency group only:

    pip install "echowatch[web]"

Rationale: EchoWatch's core is a zero-dependency, single-host stack
(CLI + MCP). The dashboard must never tax users who don't run it, so
nothing here is imported by the core package. The route handlers
below are framework-free functions returning plain dicts - the data
wiring is testable without a server - and create_app() binds them to
HTTP routes only when FastAPI is installed.

HTML pages (vertciti.com design DNA, DealDesk product spec; see
docs/design-dna-and-enterprise-gap-2026-10-21.md) are served at the
routes below; the same data as JSON lives under /api/<page>.

Routes and the layer each one reads from:

    /           situation: verdict, evidence quality, KPI band, trend,
                stories, source x sentiment, data health
                <- store + web.views (lexicon sentiment, labeled)
    /mentions   mention list, full-text via ?q=
                <- store.fetch_all, or search.search() when q is set
    /events     volume-spike events (same caliber as the brief/MCP)
                <- report.weekly.compute_hot_events
    /briefs     generated brief archive (files next to the database)
                <- <db dir>/briefs/*.{md,html}
    /settings   config values, source subscriptions, alert-rule state
                <- config + scheduler.DEFAULT_SCHEDULES + alerts
"""

from __future__ import annotations

import os
import sqlite3
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from .. import alerts, charts, search
from .. import log as logmod
from ..config import APP_NAME, DEFAULT_DB_PATH, DEFAULT_USER_AGENT
from ..models import Item
from ..report import weekly
from ..scheduler import DEFAULT_SCHEDULES
from ..store import Store
from . import auth, i18n, views

TEMPLATES_DIR = Path(__file__).parent / "templates"
STATIC_DIR = Path(__file__).parent / "static"


def _aware(dt: datetime | None) -> datetime:
    """UTC-aware copy; an undated item sorts first (callers filter undated items out beforehand)."""
    if dt is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _item_dict(item: Item) -> dict:
    return {
        "source": item.source,
        "external_id": item.external_id,
        "title": item.title,
        "url": item.url,
        "author": item.author,
        "published_at": item.published_at.isoformat() if item.published_at else None,
    }


def _daily_series(items: list[Item], days: int) -> list[tuple[str, int]]:
    """Zero-filled daily mention counts for the last `days` days (UTC)."""
    now = datetime.now(timezone.utc)
    counts = Counter(
        _aware(i.published_at).date()
        for i in items
        if i.published_at is not None
    )
    start = now.date() - timedelta(days=days - 1)
    return [
        ((start + timedelta(days=k)).isoformat(),
         counts.get(start + timedelta(days=k), 0))
        for k in range(days)
    ]


def _ensure_search_index(db_path: str, items: list[Item]) -> None:
    """Sync the FTS5 index with the store when it has drifted.

    Cheap drift check (row counts); re-indexing replaces rows by
    item_key, so this is idempotent.
    """
    conn = search.connect(db_path)
    try:
        (indexed,) = conn.execute("SELECT COUNT(*) FROM items_fts").fetchone()
        if indexed != len(items):
            search.index_items(conn, items)
    finally:
        conn.close()


def _sentiment_distribution(items: list[Item]) -> dict:
    """Pos/neu/neg counts over every stored item, lexicon caliber."""
    split = Counter(views.polarity(views.sentiment_of(i)) for i in items)
    return {
        "positive": split.get("pos", 0),
        "neutral": split.get("neu", 0),
        "negative": split.get("neg", 0),
        "backend": "lexicon",
        "caliber": "estimated - lexicon baseline; the dashboard never calls the LLM per mention",
    }


def overview(db_path: str = DEFAULT_DB_PATH) -> dict:
    """GET / - headline numbers and hot-event cards. Data: store + analysis."""
    store = Store(db_path)
    try:
        items = store.fetch_all()
        total = store.count()
    finally:
        store.close()
    now = datetime.now(timezone.utc)
    dated = [i for i in items if i.published_at is not None]
    last_24h = sum(1 for i in dated if _aware(i.published_at) >= now - timedelta(hours=24))
    today = sum(1 for i in dated if _aware(i.published_at).date() == now.date())
    sources: list[dict[str, Any]] = [
        {"source": name, "count": count}
        for name, count in Counter(i.source for i in items).most_common()
    ]
    daily14 = _daily_series(items, 14)
    return {
        "page": "overview",
        "data_sources": ["store", "analysis"],
        "mention_volume": {"total": total, "last_24h": last_24h, "today_utc": today},
        "sources": sources,
        "charts": {
            "daily_volume_svg": charts.daily_bars(daily14),
            "source_mix_svg": charts.source_bars(
                [(s["source"], s["count"]) for s in sources]
            ),
            "window_days": 14,
        },
        "sentiment_distribution": _sentiment_distribution(items),
        "hot_events": weekly.compute_hot_events(items, keyword="", limit=5),
        "latest_mentions": [_item_dict(i) for i in items[:5]],
    }


def mentions(db_path: str = DEFAULT_DB_PATH, q: str = "", limit: int = 50) -> dict:
    """GET /mentions - mention list. Data: store, or search when ?q= is set."""
    store = Store(db_path)
    try:
        items = store.fetch_all()
        if not q:
            return {
                "page": "mentions",
                "data_sources": ["store"],
                "query": q,
                "items": [_item_dict(i) for i in items[:limit]],
                "limit": limit,
            }
    finally:
        store.close()
    _ensure_search_index(db_path, items)
    by_key = {f"{i.source}:{i.external_id}": i for i in items}
    conn = search.connect(db_path)
    try:
        hits = search.search(conn, q, limit=limit)
    finally:
        conn.close()
    results = []
    for hit in hits:
        entry = {
            "item_key": hit.item_key,
            "title": hit.title,
            "snippet": hit.snippet,
            "rank": hit.rank,
        }
        item = by_key.get(hit.item_key)
        if item is not None:
            entry.update(
                {
                    "source": item.source,
                    "url": item.url,
                    "author": item.author,
                    "published_at": (
                        item.published_at.isoformat() if item.published_at else None
                    ),
                }
            )
        results.append(entry)
    return {
        "page": "mentions",
        "data_sources": ["search"],
        "query": q,
        "items": results,
        "limit": limit,
    }


def events(db_path: str = DEFAULT_DB_PATH) -> dict:
    """GET /events - volume-spike events. Data: report.weekly (shared caliber).

    Story clustering (analysis.cluster) is still a stub; until it
    lands, events are the same spike events the brief and the MCP
    hot_events tool report.
    """
    store = Store(db_path)
    try:
        items = store.fetch_all()
    finally:
        store.close()
    source_counts = Counter(i.source for i in items).most_common()
    return {
        "page": "events",
        "data_sources": ["analysis"],
        "events": weekly.compute_hot_events(items, keyword="", limit=10),
        "charts": {
            "daily_volume_svg": charts.daily_bars(_daily_series(items, 30)),
            "source_mix_svg": charts.source_bars(source_counts),
            "window_days": 30,
        },
        "note": "volume-spike events; story clustering (analysis.cluster) pending",
    }


def briefs_dir_for(db_path: str) -> Path:
    """Where generated brief files live: a `briefs/` dir next to the DB."""
    return Path(db_path).resolve().parent / "briefs"


def briefs(db_path: str = DEFAULT_DB_PATH) -> dict:
    """GET /briefs - archive of generated periodic briefs. Data: report."""
    folder = briefs_dir_for(db_path)
    found: list[dict] = []
    if folder.is_dir():
        files = sorted(
            (p for p in folder.iterdir() if p.suffix in (".md", ".html") and p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for p in files:
            stat = p.stat()
            found.append(
                {
                    "name": p.name,
                    "format": "markdown" if p.suffix == ".md" else "html",
                    "size_bytes": stat.st_size,
                    "modified_at": datetime.fromtimestamp(
                        stat.st_mtime, timezone.utc
                    ).isoformat(),
                }
            )
    return {
        "page": "briefs",
        "data_sources": ["report"],
        "briefs_dir": str(folder),
        "briefs": found,
    }


def settings(db_path: str = DEFAULT_DB_PATH) -> dict:
    """GET /settings - config, subscriptions, alert rules. Data: config + alerts + scheduler + store."""
    store = Store(db_path)
    try:
        total = store.count()
        items = store.fetch_all()
    finally:
        store.close()
    dated = [i.published_at for i in items if i.published_at is not None]
    return {
        "page": "settings",
        "data_sources": ["config", "alerts", "scheduler", "store"],
        "app": {
            "name": APP_NAME,
            "db_name": Path(db_path).name,  # the server path itself is shown to admins only (settings page)
            "user_agent": DEFAULT_USER_AGENT,
        },
        "store": {
            "total_items": total,
            "sources": sorted({i.source for i in items}),
            "published_range": {
                "earliest": min(dated).isoformat() if dated else None,
                "latest": max(dated).isoformat() if dated else None,
            },
        },
        "subscriptions": [
            {
                "source": s.source,
                "interval_minutes": s.interval_minutes,
                "keywords": s.keywords,
                "enabled": s.enabled,
                "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None,
            }
            for s in DEFAULT_SCHEDULES
        ],
        "alert_rules": {
            "known_metrics": list(alerts.KNOWN_METRICS),
            "persisted_rules": [],
            "note": "rules are operator-defined in code/config; none persisted yet",
        },
    }


#: (path, handler, page title) - the JSON table; create_app() serves
#: each under /api<path> (and "/" as /api/overview).
ROUTES = [
    ("/", overview, "Overview"),
    ("/mentions", mentions, "Mentions"),
    ("/events", events, "Events"),
    ("/briefs", briefs, "Briefs"),
    ("/settings", settings, "Settings"),
]

# --------------------------------------------------------------------
# HTML surface. Page builders live in pages.py and form actions in
# actions.py (both framework-free); this module only binds them.
# --------------------------------------------------------------------

from . import actions, pages

# Re-exported for callers and tests that address the dashboard via app.
PAGES = pages.PAGES
NAV = pages.NAV
VERDICT_WORDS = pages.VERDICT_WORDS
STATUS_WORDS = pages.STATUS_WORDS
POL_WORDS = pages.POL_WORDS
overview_page = pages.overview_page
mentions_page = pages.mentions_page

#: Hard cap on a form body: every legitimate form here is a few KB.
MAX_FORM_BYTES = 64 * 1024


def render_page(template: str, context: dict) -> str:
    """Render one page with Jinja2 (optional `web` dependency group)."""
    from jinja2 import Environment, FileSystemLoader, select_autoescape

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    env.filters["safe_url"] = safe_url
    return env.get_template(template).render(**context)


def safe_url(value: object) -> str:
    """A collected link as an href: http(s) only. Anything else (javascript:,
    data:, vbscript:, a bare word) becomes "" so the template drops the link -
    collected URLs are third-party content."""
    text = ("" if value is None else str(value)).strip()
    low = text.lower()
    if low.startswith(("http://", "https://")) and not any(c in text for c in " \t\r\n\"'<>"):
        return text
    return ""


def same_origin(headers: dict, host: str) -> bool:
    """CSRF guard for POSTs: a browser sends Origin (or Referer) on
    cross-site form posts; reject any that names another host. Requests
    with neither header (curl, scripts on the box) are allowed - the
    dashboard binds to 127.0.0.1 by default."""
    from urllib.parse import urlsplit

    for name in ("origin", "referer"):
        value = headers.get(name)
        if value:
            return urlsplit(value).netloc == host
    return True


def parse_form(body: bytes) -> dict:
    """application/x-www-form-urlencoded -> {name: last value}."""
    from urllib.parse import parse_qsl

    return dict(parse_qsl(body.decode("utf-8", errors="replace"), keep_blank_values=True))


def receipt_api(db_path: str = DEFAULT_DB_PATH, window: str = views.DEFAULT_WINDOW, sub: str = "") -> dict:
    """GET /api/receipt - the verdict and the digest of the inputs it came from."""
    ctx = pages.overview_page(db_path, window=window, sub=sub)
    sit = ctx["sit"]
    return {
        "scope": sit.keyword or "all mentions", "window": sit.window, "verdict": sit.verdict,
        "evidence_quality": sit.confidence, "receipt": ctx["receipt"],
        "distance_to_next": ctx["distance"],
        "reasons": [{"key": k, "text": text} for k, text in ctx["reasons"]],
    }


#: Demo mode (ECHOWATCH_DEMO=1): requests per client per minute, and paths
#: that would hand out the raw store (real author names) - closed on the demo.
DEMO_RATE_PER_MINUTE = 120
DEMO_CLOSED = ("/backup.db", "/api/")
DEMO_OPEN = ("/api/receipt", "/api/docs", "/api/v1/openapi.json")  # receipts and the API reference stay readable
#: Live web searches per client address per hour on the sandbox, across all of
#: that client's boxes (a fresh cookie must not mean a fresh quota).
LIVE_SEARCH_PER_HOUR = 6

#: Sandbox mode (ECHOWATCH_SANDBOX=1): writes stay inside the visitor's own copy,
#: so everything is allowed except what reaches outside it - network collection,
#: webhooks and email, LLM calls, people and tokens, bulk imports, purges.
SANDBOX_CLOSED = ("/users/", "/tokens/", "/sources/collect", "/sources/schedule", "/alerts/check",
                  "/alerts/rules/test", "/ai/run", "/import", "/retention/prune")


#: Actions that wait on the network; run off the event loop.
SLOW_ACTIONS = ("/live/search",)


class RateLimiter:
    """Sliding one-minute window per client key. In memory: one process, no state to keep."""

    def __init__(self, per_minute: int, window: float = 60.0) -> None:
        self.per_minute = per_minute
        self.window = window
        self.hits: dict[str, list[float]] = {}

    def allow(self, key: str, now: float | None = None) -> bool:
        import time

        now = now or time.monotonic()
        recent = [t for t in self.hits.get(key, []) if now - t < self.window]
        if len(recent) >= self.per_minute:
            self.hits[key] = recent
            return False
        recent.append(now)
        self.hits[key] = recent
        if len(self.hits) > 10_000:  # bound memory under a scan
            self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < self.window}
        return True


#: One per process, shared by every sandbox box's app.
_LIVE_LIMITER = RateLimiter(LIVE_SEARCH_PER_HOUR, window=3600)

#: Sign-in lockout: this many failures inside the window locks the account
#: (and, more generously, the client address) until the window passes.
LOGIN_FAILS_PER_ACCOUNT = 5
LOGIN_FAILS_PER_CLIENT = 20
LOGIN_LOCK_SECONDS = 15 * 60


class LoginThrottle:
    """Failed sign-ins per (account, client) pair and per client, in a sliding window (one process).

    A locked sign-in is refused before the password is even checked, so a
    guesser learns nothing and costs nothing. Failures are counted per
    (account, client address) pair rather than per account alone, so someone
    who is not signed in cannot lock a named person out from their own address
    by failing on purpose; the per-client limit still caps one address across
    every account. The real person waits out the window (15 minutes) only for
    failures from their own address.
    """

    def __init__(self, per_account: int = LOGIN_FAILS_PER_ACCOUNT, per_client: int = LOGIN_FAILS_PER_CLIENT,
                 window: float = LOGIN_LOCK_SECONDS) -> None:
        self.limits = {"account": per_account, "client": per_client}
        self.window = window
        self.fails: dict[tuple[str, ...], list[float]] = {}

    def _recent(self, key: tuple[str, ...], now: float) -> list[float]:
        recent = [t for t in self.fails.get(key, []) if now - t < self.window]
        if recent:
            self.fails[key] = recent
        else:
            self.fails.pop(key, None)
        return recent

    def locked(self, account: str, client: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        return (len(self._recent(("account", account.lower(), client), now)) >= self.limits["account"]
                or len(self._recent(("client", client), now)) >= self.limits["client"])

    def failed(self, account: str, client: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        for key in (("account", account.lower(), client), ("client", client)):
            self.fails.setdefault(key, []).append(now)
        if len(self.fails) > 10_000:  # bound memory under a scan
            self.fails = {k: v for k, v in self.fails.items() if v and now - v[-1] < self.window}

    def succeeded(self, account: str, client: str = "") -> None:
        self.fails.pop(("account", account.lower(), client), None)


def proxy_hops() -> int:
    """How many trusted reverse proxies stand in front (ECHOWATCH_PROXY_HOPS, default 1)."""
    try:
        return max(0, int(os.environ.get("ECHOWATCH_PROXY_HOPS", "1")))
    except ValueError:
        return 1


def client_key(headers: dict, peer: str, hops: int | None = None) -> str:
    """The client address a rate limit is keyed on.

    Each proxy appends the address it saw to X-Forwarded-For, so the trustworthy
    entry is the one `hops` from the right: with one proxy (Vercel, Render, one
    nginx) that is the last entry. The first entry is whatever the client
    typed, so keying on it let a scanner rotate the header and never be
    throttled. ECHOWATCH_PROXY_HOPS=0 (no proxy) keys on the socket peer.
    """
    hops = proxy_hops() if hops is None else hops
    if hops <= 0:
        return peer
    entries = [h.strip() for h in headers.get("x-forwarded-for", "").split(",") if h.strip()]
    if len(entries) >= hops:
        return entries[-hops]
    return peer


def brief_file(db_path: str, name: str) -> Path | None:
    """A generated brief by file name - never a path: no separators, only .md/.html in the folder."""
    if not name or "/" in name or "\\" in name or name.startswith(".") or Path(name).suffix not in (".md", ".html"):
        return None
    path = briefs_dir_for(db_path) / name
    return path if path.is_file() else None


# Session helpers live in web.auth; these names stay importable from here.
PUBLIC_PATHS = auth.PUBLIC_PATHS
SESSION_COOKIE = auth.SESSION_COOKIE
SESSION_HOURS = auth.SESSION_HOURS
make_session = auth.make_session
session_user_id = auth.session_user_id
valid_session = auth.valid_session


def _session_secret(db_path: str) -> bytes:
    """Per-installation signing key, generated once and kept in the workspace."""
    import secrets

    from ..workspace import Workspace

    env = os.environ.get("ECHOWATCH_SESSION_SECRET")
    if env:
        return env.encode()
    ws = Workspace(db_path)
    try:
        value = ws.get_setting("session_secret")
        if not value:
            value = secrets.token_hex(32)
            ws.set_setting("session_secret", value)
        return value.encode()
    finally:
        ws.close()


#: Content-Security-Policy for every dashboard response. No inline scripts
#: anywhere (static/ew.js carries the behaviour); inline *styles* are the
#: server-rendered bar widths, so style-src keeps 'unsafe-inline'.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
       "form-action 'self'")

LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


def allowed_host_names(extra: list[str] | None = None) -> set[str]:
    """Host names the open-mode dashboard answers to: loopback, ECHOWATCH_ALLOWED_HOSTS, `extra`."""
    names = set(LOOPBACK_HOSTS)
    names.update(h.strip().lower() for h in os.environ.get("ECHOWATCH_ALLOWED_HOSTS", "").split(",") if h.strip())
    names.update(h.strip().lower() for h in (extra or []) if h and h.strip())
    return names


def host_allowed(host_header: str, allowed: set[str]) -> bool:
    """The Host header's name (port dropped) must be on the list; '0.0.0.0' and '::' mean any."""
    from urllib.parse import urlsplit

    if "0.0.0.0" in allowed or "::" in allowed:
        return True
    name = (urlsplit("//" + (host_header or "").strip()).hostname or "").lower()
    return bool(name) and name in allowed


def create_app(db_path: str = DEFAULT_DB_PATH, config_dir: str = "configs",
               allowed_hosts: list[str] | None = None):
    """Build the FastAPI app. Requires the optional `web` dependency group.

    Set ECHOWATCH_PASSWORD or create an account to require a login for every
    page and action (health and version stay public for probes). Without
    either the dashboard is open - bind it to localhost (the default) or put
    it behind your own authenticating proxy.

    `allowed_hosts` (what `echowatch serve` passes: the bind address, loopback
    names and ECHOWATCH_ALLOWED_HOSTS) is enforced on every request while the
    dashboard is open: a page on another origin that rebinds its DNS name to
    127.0.0.1 then fails the Host check instead of reaching the workspace.
    None skips the check (tests, embedders that front the app themselves).
    """
    try:
        from fastapi import FastAPI
        from fastapi.responses import (
            HTMLResponse,
            JSONResponse,
            PlainTextResponse,
            RedirectResponse,
            Response,
        )
        from fastapi.staticfiles import StaticFiles
    except ImportError as exc:  # pragma: no cover - env without web group
        raise RuntimeError(
            "Web dashboard needs the optional web group: "
            'pip install "echowatch[web]"'
        ) from exc

    app = FastAPI(title=f"{APP_NAME} dashboard")
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    password = os.environ.get("ECHOWATCH_PASSWORD", "")
    demo = pages.demo_mode()
    sandbox = pages.sandbox_mode()
    limiter = RateLimiter(DEMO_RATE_PER_MINUTE)
    live_limiter = _LIVE_LIMITER
    login_throttle = LoginThrottle()
    hosts_ok = allowed_host_names(allowed_hosts) if allowed_hosts is not None else None
    weblog = logmod.get("web")
    _secret: list[bytes] = []

    def secret() -> bytes:
        if not _secret:
            _secret.append(_session_secret(db_path))
        return _secret[0]

    def demo_gate(request):
        """Read-only public demo: refuse writes and raw exports, throttle each client."""
        from urllib.parse import urlsplit

        path = request.url.path
        headers = {k.lower(): v for k, v in request.headers.items()}
        if not limiter.allow(client_key(headers, request.client.host if request.client else "")):
            return PlainTextResponse("too many requests - this is a shared demo", status_code=429,
                                     headers={"Retry-After": "60"})
        if sandbox and path == "/live/search" and not live_limiter.allow(
                client_key(headers, request.client.host if request.client else "")):
            return RedirectResponse("/mentions?" + urlencode({"msg": "error: live search limit reached"}),
                                    status_code=303)
        if request.method not in ("GET", "HEAD") and path not in ("/login", "/logout"):
            if sandbox and not path.startswith(SANDBOX_CLOSED + DEMO_CLOSED):
                return None
            back = urlsplit(headers.get("referer", "")).path or "/"
            back = back if back.startswith("/") and not back.startswith("//") else "/"
            msg = "sandbox: not available here" if sandbox else "demo: read-only"
            return RedirectResponse(back + "?" + urlencode({"msg": msg}), status_code=303)
        if path.startswith(DEMO_CLOSED) and not path.startswith(DEMO_OPEN):
            return PlainTextResponse("not available on the public demo", status_code=403)
        return None

    def resolve(request) -> tuple[auth.Identity | None, bool]:
        """(identity, sign-in required). Open mode needs no sign-in at all."""
        from ..workspace import Workspace

        ws = Workspace(db_path)
        try:
            accounts = ws.accounts()
            required = bool(password) or accounts.count() > 0
            if not required:
                return auth.OPEN, False
            headers = {k.lower(): v for k, v in request.headers.items()}
            ident = auth.identify(accounts, headers, request.cookies.get(SESSION_COOKIE, ""), secret(), password)
            return ident, True
        finally:
            ws.close()

    def forbidden(request, ident: auth.Identity):
        from urllib.parse import urlsplit

        path = request.url.path
        msg = f"error: your role ({ident.role}) cannot do this"
        if path.startswith("/api/"):
            return JSONResponse({"error": {"code": "forbidden", "message": msg[7:]}}, status_code=403)
        if request.method == "POST":
            back = urlsplit(request.headers.get("referer", "")).path or "/"
            back = back if back.startswith("/") and not back.startswith("//") else "/"
            return RedirectResponse(back + "?" + urlencode({"msg": msg}), status_code=303)
        return PlainTextResponse(msg[7:], status_code=403)

    @app.middleware("http")
    async def _auth(request, call_next):
        started = time.monotonic()
        request_id = logmod.new_request_id(request.headers.get("x-request-id", ""))
        token = logmod.REQUEST_ID.set(request_id)
        try:
            response = demo_gate(request) if demo else None
            path = request.url.path
            ident, required = auth.OPEN, False
            if response is None and not path.startswith(PUBLIC_PATHS):
                try:
                    ident, required = resolve(request)
                except sqlite3.DatabaseError as exc:  # the workspace cannot be opened: say so, never guess
                    weblog.error("database unavailable", extra={"path": path, "reason": f"{type(exc).__name__}: {exc}"[:200]})
                    response = _error_page(request, 503, "数据库暂时不可用",
                                           "本机数据库打不开或已损坏；页面上不会显示任何猜测的数字。")
            if response is None and not path.startswith(PUBLIC_PATHS):
                if ident is None:
                    if request.method == "GET" and not path.startswith("/api/"):
                        response = RedirectResponse("/login?" + urlencode({"next": path}), 303)
                    elif path.startswith("/api/"):
                        response = JSONResponse({"error": {"code": "unauthorized",
                                                           "message": "sign in or send a Bearer API token"}},
                                                status_code=401, headers={"WWW-Authenticate": "Bearer"})
                    else:
                        response = PlainTextResponse("login required", status_code=401)
                elif required and not auth.allowed(ident, request.method, path):
                    response = forbidden(request, ident)
                elif (not required and hosts_ok is not None and not demo
                      and not host_allowed(request.headers.get("host", ""), hosts_ok)):
                    # Open mode answers only to the names it was started for (DNS rebinding guard).
                    response = PlainTextResponse(
                        "unexpected Host header: add it to ECHOWATCH_ALLOWED_HOSTS or sign in with an account",
                        status_code=400)
                else:
                    request.state.identity = ident
            if response is None:
                try:
                    response = await call_next(request)
                except Exception as exc:  # noqa: BLE001 - one honest error page instead of a bare 500
                    response = await _server_error(request, exc)
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "same-origin")
            response.headers.setdefault("Content-Security-Policy", CSP)
            response.headers.setdefault("X-Request-ID", request_id)
            weblog.info("request", extra={"method": request.method, "path": path, "status": response.status_code,
                                          "ms": round((time.monotonic() - started) * 1000)})
            return response
        finally:
            logmod.REQUEST_ID.reset(token)

    def _wants_json(request) -> bool:
        return request.url.path.startswith("/api/")

    def _error_page(request, status: int, headline: str, detail: str):
        if _wants_json(request):
            code = {404: "not_found", 503: "unavailable"}.get(status, "server_error")
            return JSONResponse({"error": {"code": code, "message": detail,
                                           "request_id": logmod.REQUEST_ID.get()}}, status_code=status)
        lang = request.query_params.get("lang", "zh")
        ctx = pages.shell(request.url.path, lang, {})
        ctx.update({"status": status, "headline": headline, "detail": detail, "request_id": logmod.REQUEST_ID.get(),
                    "me": getattr(request.state, "identity", None)})
        return HTMLResponse(render_page("error.html", ctx), status_code=status)

    async def _http_error(request, exc):
        if exc.status_code == 404:
            return _error_page(request, 404, "找不到这个页面", "链接可能有误，或这一页已经不存在。")
        if exc.status_code >= 500:
            weblog.error("http error", extra={"path": request.url.path, "status": exc.status_code})
            return _error_page(request, exc.status_code, "页面出错了", "服务器处理这个请求时出错；数据没有变化。")
        return PlainTextResponse(str(exc.detail), status_code=exc.status_code, headers=getattr(exc, "headers", None))

    async def _server_error(request, exc):
        weblog.error("unhandled error", exc_info=(type(exc), exc, exc.__traceback__),
                     extra={"path": request.url.path})
        if isinstance(exc, sqlite3.DatabaseError):
            return _error_page(request, 503, "数据库暂时不可用", "本机数据库打不开或已损坏；页面上不会显示任何猜测的数字。")
        return _error_page(request, 500, "页面出错了", "服务器处理这个请求时出错；数据没有变化。")

    from starlette.exceptions import HTTPException as _HTTPException

    app.add_exception_handler(_HTTPException, _http_error)

    def identity_of(request) -> auth.Identity:
        return getattr(request.state, "identity", auth.OPEN)

    def has_accounts() -> bool:
        from ..workspace import Workspace

        ws = Workspace(db_path)
        try:
            return ws.accounts().count() > 0
        finally:
            ws.close()

    def login_page(request):
        lang = request.query_params.get("lang", "zh")
        ctx = pages.shell("/login", lang, {})
        accounts_on = has_accounts()
        ctx.update({"next": request.query_params.get("next", "/"), "error": request.query_params.get("error"),
                    "auth_on": bool(password) or accounts_on, "accounts_on": accounts_on,
                    "shared_on": bool(password)})
        return HTMLResponse(render_page("login.html", ctx))

    async def login_post(request):
        import asyncio
        import hmac

        from ..workspace import Workspace

        form = parse_form(await request.body())
        nxt = form.get("next", "/")
        if not nxt.startswith("/") or nxt.startswith("//"):
            nxt = "/"
        email, given = form.get("email", "").strip(), form.get("password", "")
        user_id, actor, epoch = None, "shared-password", 0
        headers = {k.lower(): v for k, v in request.headers.items()}
        client = client_key(headers, request.client.host if request.client else "")
        account_key = email or "shared-password"
        if login_throttle.locked(account_key, client):
            _audit(db_path, "locked sign-in", "login", "refused: too many failures, locked for 15 minutes")
            return RedirectResponse("/login?" + urlencode({"next": nxt, "error": "locked"}), status_code=303)
        if email:
            ws = Workspace(db_path)
            try:
                accounts = ws.accounts()
                user = accounts.authenticate(email, given)
                # The audit log names a person only when that account exists: whatever
                # else was typed into the e-mail box (often a password) is not recorded.
                actor = email if (user is not None or accounts.by_email(email) is not None) else "unknown email"
            finally:
                ws.close()
            if user is not None:
                user_id, actor, epoch = user.id, user.label, user.session_epoch
        elif password and hmac.compare_digest(given.encode(), password.encode()):
            user_id = 0  # legacy shared password, audited as such
        if user_id is not None:
            login_throttle.succeeded(account_key, client)
            resp = RedirectResponse(nxt, status_code=303)
            if user_id == 0:
                # signed with a key bound to this password and the shared epoch: a new
                # password or a shared sign-out ends the cookie (auth.shared_session_key)
                ws = Workspace(db_path)
                try:
                    shared_epoch = ws.accounts().shared_session_epoch()
                finally:
                    ws.close()
                cookie = make_session(auth.shared_session_key(secret(), password, shared_epoch), user_id=0)
            else:
                cookie = make_session(secret(), user_id=user_id, epoch=epoch)
            resp.set_cookie(SESSION_COOKIE, cookie,
                            max_age=SESSION_HOURS * 3600,
                            httponly=True, samesite="lax", secure=request.url.scheme == "https")
            _audit(db_path, actor, "login", "ok")
            return resp
        login_throttle.failed(account_key, client)
        await asyncio.sleep(1.0)  # slow down guessing
        _audit(db_path, actor[:120], "login", "failed")
        return RedirectResponse("/login?" + urlencode({"next": nxt, "error": "1"}), status_code=303)

    def logout(request):
        """Sign out everywhere: the person's session epoch moves on, so every cookie
        they hold (this browser, a stolen copy, another device) stops working."""
        from ..workspace import Workspace

        ident = identity_of(request)
        if ident.user is not None and ident.user.id and ident.via == "session":
            ws = Workspace(db_path)
            try:
                ws.accounts().end_sessions(ident.user.id)
            finally:
                ws.close()
            _audit(db_path, ident.actor, "logout", "all sessions ended")
        elif ident.via == "shared":
            # The shared password is one identity held by everyone who knows it, so
            # signing it out ends every shared-password session, on every device.
            ws = Workspace(db_path)
            try:
                ws.accounts().end_shared_sessions()
            finally:
                ws.close()
            _audit(db_path, ident.actor, "logout", "all shared-password sessions ended")
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(SESSION_COOKIE)
        return resp

    app.router.add_route("/login", login_page, methods=["GET"])
    app.router.add_route("/login", login_post, methods=["POST"])
    app.router.add_route("/logout", logout, methods=["POST"])

    def backup_download(request):
        import tempfile

        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        src, dst = sqlite3.connect(db_path), sqlite3.connect(tmp.name)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        data = Path(tmp.name).read_bytes()
        os.unlink(tmp.name)
        _audit(db_path, identity_of(request).actor, "backup.download", f"{len(data)} bytes")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
        return Response(data, media_type="application/vnd.sqlite3",
                        headers={"Content-Disposition": f'attachment; filename="echowatch-{stamp}.db"'})

    app.router.add_route("/backup.db", backup_download, methods=["GET"])

    async def api_v1(request):
        from . import api_v1 as v1

        if request.method != "GET":
            headers = {k.lower(): v for k, v in request.headers.items()}
            if not same_origin(headers, headers.get("host", "")):
                return JSONResponse({"error": {"code": "forbidden", "message": "cross-site request rejected"}},
                                    status_code=403)
        body = await request.body()
        if len(body) > MAX_FORM_BYTES:
            return JSONResponse({"error": {"code": "too_large", "message": "request body too large"}}, status_code=413)
        status, payload = v1.dispatch(db_path, request.method, request.url.path, dict(request.query_params),
                                      body, identity_of(request))
        return JSONResponse(payload, status_code=status)

    def api_openapi(request):
        from . import api_v1 as v1

        return JSONResponse(v1.openapi())

    def api_docs(request):
        from . import api_v1 as v1

        lang = request.query_params.get("lang", "zh")
        ctx = pages.shell("/api/docs", lang, {})
        ctx.update({"routes": v1.ROUTES, "me": identity_of(request), "max_per_page": v1.MAX_PER_PAGE})
        return HTMLResponse(render_page("api_docs.html", ctx))

    app.router.add_route("/api/v1/openapi.json", api_openapi, methods=["GET"])
    app.router.add_route("/api/docs", api_docs, methods=["GET"])
    app.router.add_route("/api/v1/{rest:path}", api_v1, methods=["GET", "POST", "PUT", "PATCH", "DELETE"])

    def brief_download(request):
        path = brief_file(db_path, request.path_params["name"])
        if path is None:
            return PlainTextResponse("no such brief", status_code=404)
        is_html = path.suffix == ".html"
        disposition = "attachment" if request.query_params.get("download") else "inline"
        return Response(
            path.read_bytes(),
            media_type="text/html; charset=utf-8" if is_html else "text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'{disposition}; filename="{path.name}"',
                     # a brief is a static document: no scripts, nothing loaded from elsewhere
                     "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:"},
        )

    app.router.add_route("/briefs/file/{name}", brief_download, methods=["GET"])

    @app.get("/healthz")
    def _healthz():
        """Readiness: the database opens read-only and answers; 503 with the reason when it does not.

        Opens read-only so the probe never creates or migrates anything. A
        database that does not exist yet (fresh install before the first
        fetch) is reported as such, not as a failure.
        """
        from .. import __version__

        if not Path(db_path).exists():
            return {"status": "ok", "items": 0, "database": "not created yet", "version": __version__}
        try:
            conn = sqlite3.connect(f"file:{Path(db_path).resolve()}?mode=ro", uri=True, timeout=5.0)
            try:
                has_items = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'items'").fetchone()
                n = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] if has_items else 0
            finally:
                conn.close()
        except sqlite3.DatabaseError as exc:
            weblog.error("healthz: database unavailable", extra={"reason": f"{type(exc).__name__}: {exc}"[:200]})
            return JSONResponse({"status": "unavailable", "reason": f"database: {type(exc).__name__}: {exc}"[:200],
                                 "version": __version__}, status_code=503)
        return {"status": "ok", "items": n, "version": __version__}

    @app.get("/version")
    def _version() -> dict:
        from .. import __version__

        return {"name": APP_NAME, "version": __version__, "caliber": views.CALIBER_VERSION}

    @app.get("/api/overview")
    def _overview() -> dict:
        return overview(db_path)

    @app.get("/api/mentions")
    def _mentions(q: str = "", limit: int = 50) -> dict:
        return mentions(db_path, q=q, limit=limit)

    @app.get("/api/events")
    def _events() -> dict:
        return events(db_path)

    @app.get("/api/briefs")
    def _briefs() -> dict:
        return briefs(db_path)

    @app.get("/api/settings")
    def _settings() -> dict:
        return settings(db_path)

    @app.get("/api/receipt")
    def _receipt(window: str = views.DEFAULT_WINDOW, sub: str = "") -> dict:
        return receipt_api(db_path, window=window, sub=sub)

    def bind_page(path: str, builder, template: str) -> None:
        code = builder.__code__
        params = set(code.co_varnames[: code.co_argcount])
        accepted = params - {"db_path", "limit", "config_dir"}  # server-side only, never from the URL

        def page(request):  # plain Starlette route: query params pass through untyped
            kwargs = {k: v for k, v in request.query_params.items() if k in accepted}
            if "config_dir" in params:
                kwargs["config_dir"] = config_dir
            ctx = builder(db_path, **kwargs)
            ident = identity_of(request)
            ctx["me"] = ident
            if path == "/settings":
                ctx.update(actions.account_context(db_path, ident, request.query_params.get("reveal", "")))
            msg = request.query_params.get("msg", "")[:300]  # action result (post/redirect/get)
            ctx["flash"] = i18n.flash_text(msg, ctx.get("lang", "zh"))
            ctx["flash_error"] = msg.startswith("error")
            return HTMLResponse(render_page(template, ctx))

        app.router.add_route(path, page, methods=["GET"])

    for path, builder, template in PAGES:
        bind_page(path, builder, template)

    def csv_export(request):
        accepted = {"q", "src", "pol", "window", "sub", "status"}
        kwargs = {k: v for k, v in request.query_params.items() if k in accepted}
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
        return Response(
            pages.mentions_csv(db_path, **kwargs), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="echowatch-mentions-{stamp}.csv"'},
        )

    app.router.add_route("/mentions.csv", csv_export, methods=["GET"])

    def bind_action(path: str, action) -> None:
        import inspect

        wants_identity = "identity" in inspect.signature(action).parameters

        async def handler(request):
            headers = {k.lower(): v for k, v in request.headers.items()}
            if not same_origin(headers, headers.get("host", "")):
                return PlainTextResponse("cross-site form post rejected", status_code=403)
            body = await request.body()
            if len(body) > actions.LARGE_BODY.get(path, MAX_FORM_BYTES):
                return PlainTextResponse("form too large", status_code=413)
            form = parse_form(body)
            ident = identity_of(request)
            if path in SLOW_ACTIONS:  # outbound fetches: keep the event loop free
                from starlette.concurrency import run_in_threadpool

                target = await run_in_threadpool(action, db_path, form)
            else:
                target = action(db_path, form, identity=ident) if wants_identity else action(db_path, form)
            _audit(db_path, ident.actor, path.strip("/"), actions.audit_detail(form))
            return RedirectResponse(target, status_code=303)

        app.router.add_route(path, handler, methods=["POST"])

    for path, action in actions.ACTIONS.items():
        if path == "/sources/collect":
            action = partial(actions.collect_now, config_dir=config_dir)
        elif path == "/live/search":
            action = partial(actions.live_search, config_dir=config_dir)
        bind_action(path, action)

    return app


def _audit(db_path: str, actor: str, action: str, detail: str = "") -> None:
    from ..workspace import Workspace

    ws = Workspace(db_path)
    try:
        ws.audit(actor, action, detail)
    finally:
        ws.close()


def run(host: str = "127.0.0.1", port: int = 8321, db_path: str = DEFAULT_DB_PATH,
        config_dir: str = "configs") -> None:
    """Serve the dashboard with uvicorn (optional web group), plus the
    built-in scheduler (idle until switched on from the Sources page)."""
    import uvicorn

    from ..collect import AutoScheduler
    from ..workspace import Workspace

    logmod.setup()
    log = logmod.get("serve")
    if pages.sandbox_mode():
        log.info("sandbox mode: public hands-on demo (ECHOWATCH_SANDBOX=1) - outbound actions refused")
    elif pages.demo_mode():
        log.info("demo mode: read-only public showcase (ECHOWATCH_DEMO=1) - writes refused, authors pseudonymized")
    elif host not in LOOPBACK_HOSTS and not os.environ.get("ECHOWATCH_PASSWORD"):
        ws = Workspace(db_path)
        try:
            has_accounts = ws.accounts().count() > 0
        finally:
            ws.close()
        if not has_accounts and os.environ.get("ECHOWATCH_ALLOW_OPEN_BIND", "") != "1":
            raise SystemExit(
                f"refusing to serve on {host} with sign-in off: anyone who can reach this port could read and "
                "change the workspace. Create an account (echowatch users add), set ECHOWATCH_PASSWORD, bind to "
                "127.0.0.1 behind an authenticating proxy, or set ECHOWATCH_ALLOW_OPEN_BIND=1 on a trusted network.")
        log.warning("serving without sign-in on a non-loopback address", extra={"host": host})
    scheduler = AutoScheduler(db_path, config_dir)
    scheduler.start()
    try:
        uvicorn.run(create_app(db_path, config_dir, allowed_hosts=[host]), host=host, port=port,
                    log_config=None)
    finally:
        scheduler.stop()


if __name__ == "__main__":
    run()
