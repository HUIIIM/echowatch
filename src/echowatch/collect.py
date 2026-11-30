"""Collection runner: one path for the CLI, the dashboard and the scheduler.

`run_one` fetches one source for one keyword, dedupes and stores, and
never raises - a failing source is a logged outcome, not a crash, so one
dead endpoint cannot stop a collection round. `collect_subscriptions`
runs every enabled source for every subscription's search terms and logs
each run to `collection_runs`, which the Sources page shows.

`AutoScheduler` is the built-in schedule used by `echowatch serve`: a
daemon thread that, when switched on in the dashboard, collects every N
minutes, evaluates alert rules after each round and applies the retention
policy. External cron keeps
working unchanged; both write through the same functions.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from .collectors.bluesky import BlueskyCollector
from .collectors.from_config import ConfigCollector, ConfigError, discover_configs
from .collectors.gdelt import GDELTCollector
from .collectors.hn import HNCollector
from .collectors.reddit import RedditCollector
from .collectors.rss import RSSCollector
from .collectors.web import WebCollector
from .dedupe import hash_dedupe
from .store import Store
from .workspace import Workspace

COLLECTORS = {
    "hn": HNCollector,
    "web": WebCollector,
    "gdelt": GDELTCollector,
    "rss": RSSCollector,
    "reddit": RedditCollector,
    "bluesky": BlueskyCollector,
}

#: Enabled for scheduled/dashboard collection until the operator changes it:
#: keyless, search-capable sources verified live.
DEFAULT_ENABLED = {"hn", "bluesky", "google-news", "reddit", "gdelt-news", "lemmy"}

#: Sources whose keyword is a hashtag/single token: multi-word terms are skipped.
SINGLE_TOKEN_SOURCES = {"mastodon"}

#: Minimum seconds between two requests to the same source within a round
#: (documented or observed rate limits; GDELT asks for one request per 5s).
POLITE_SECONDS = {"gdelt": 6.0, "gdelt-news": 6.0, "reddit": 3.0, "stackoverflow": 1.0, "github-issues": 7.0}
DEFAULT_POLITE_SECONDS = 1.0

#: Not collectable here, and why - shown on the Sources page (the blind-spot declaration).
BLIND_SPOTS = [
    ("X / Twitter", "paid API only (pay-per-read since 2026-02); no free search"),
    ("Instagram · Facebook", "no public search API; Meta Graph API covers only your own pages"),
    ("TikTok", "Research API restricted to approved academic use"),
    ("LinkedIn", "no public post search API"),
    ("YouTube", "needs a Google API key (10,000 quota units/day); not bundled"),
    ("WeChat · Weibo · Douyin", "no open search API; FTS5 tokenizer is not CJK-aware yet"),
    ("Broadcast TV · radio · print", "licensed data only"),
    ("Private groups · DMs · paywalled content", "not public; never collected"),
]


def resolve_collector(source: str, config_dir: str):
    """Code collectors win; otherwise look the name up in configs/. None if unknown."""
    cls = COLLECTORS.get(source)
    if cls is not None:
        return cls()
    try:
        cfg = discover_configs(config_dir).get(source)
    except ConfigError:
        return None
    return ConfigCollector(cfg) if cfg is not None else None


def available_sources(config_dir: str) -> list[dict]:
    rows: list[dict[str, Any]] = [{"name": n, "kind": "code", "type": "", "cadence_minutes": None}
                                  for n in sorted(COLLECTORS)]
    try:
        configs = discover_configs(config_dir)
    except ConfigError as exc:
        return rows + [{"name": "(config error)", "kind": "error", "type": str(exc), "cadence_minutes": None}]
    for name, cfg in sorted(configs.items()):
        if name not in COLLECTORS:
            rows.append({"name": name, "kind": "config", "type": cfg.type, "cadence_minutes": cfg.cadence_minutes})
    return rows


def run_one(db_path: str, source: str, keyword: str, config_dir: str = "configs",
            since: datetime | None = None, ws: Workspace | None = None) -> dict:
    """Fetch, dedupe, store. Returns {source, keyword, fetched, inserted, error}."""
    started = datetime.now(timezone.utc)
    result: dict[str, Any] = {"source": source, "keyword": keyword, "fetched": 0, "inserted": 0, "error": ""}
    collector = resolve_collector(source, config_dir)
    if collector is None:
        result["error"] = f"unknown source {source!r}"
    else:
        try:
            items = collector.fetch(keyword, since=since)
            unique = hash_dedupe(items)
            store = Store(db_path)
            try:
                inserted, _skipped = store.insert_many(unique)
            finally:
                store.close()
            result.update(fetched=len(items), inserted=inserted)
        except Exception as exc:  # noqa: BLE001 - a dead source is an outcome, not a crash
            result["error"] = f"{type(exc).__name__}: {exc}"[:300]
    if ws is not None:
        ws.log_collection_run(source, keyword, result["fetched"], result["inserted"], result["error"], started)
    return result


#: Fast keyless sources for a one-off live search (dashboard "search the web now").
LIVE_SOURCES = ("hn", "bluesky", "google-news")
#: Same, for a word in Chinese/Japanese/Korean: the Chinese Google News edition
#: covers CJK publishers the English edition barely indexes.
LIVE_SOURCES_CJK = ("hn", "bluesky", "google-news-zh")


def live_sources(keyword: str) -> tuple[str, ...]:
    cjk = any("\u3040" <= ch <= "\u30ff" or "\u3400" <= ch <= "\u9fff" or "\uac00" <= ch <= "\ud7af"
              for ch in keyword)
    return LIVE_SOURCES_CJK if cjk else LIVE_SOURCES


def live_search(db_path: str, keyword: str, config_dir: str = "configs", days: int = 30,
                deadline: float = 20.0) -> list[dict]:
    """Fetch one keyword from its live_sources() in parallel and store what comes back.

    Sources that have not answered within `deadline` seconds are left out of
    the result (their thread may still finish and store later), so a slow
    source cannot hold the request past a serverless time limit.
    """
    since = datetime.now(timezone.utc) - timedelta(days=days)
    results: dict[str, dict] = {}

    def one(source: str) -> None:
        results[source] = run_one(db_path, source, keyword, config_dir, since=since)

    sources = live_sources(keyword)
    threads = [threading.Thread(target=one, args=(s,), daemon=True) for s in sources]
    for t in threads:
        t.start()
    end = time.monotonic() + deadline
    for t in threads:
        t.join(max(0.0, end - time.monotonic()))
    return [results.get(s) or {"source": s, "keyword": keyword, "fetched": 0, "inserted": 0,
                                "error": "no answer in time"} for s in sources]


def search_terms(ws: Workspace) -> list[str]:
    """Keywords to fetch: every subscription's any-of terms, else its must-have terms joined."""
    terms: list[str] = []
    for sub in ws.subscriptions():
        for term in sub.any_terms or [" ".join(sub.all_terms)]:
            if term and term.lower() not in (t.lower() for t in terms):
                terms.append(term)
    return terms


def sleep(seconds: float) -> None:  # indirection so tests can skip the politeness wait
    time.sleep(seconds)


def collect_subscriptions(db_path: str, config_dir: str = "configs", days: int = 2) -> list[dict]:
    """One collection round: enabled sources x subscription terms, rate-limit polite."""
    ws = Workspace(db_path)
    try:
        enabled = ws.enabled_sources([s["name"] for s in available_sources(config_dir)], DEFAULT_ENABLED)
        since = datetime.now(timezone.utc) - timedelta(days=days) if days else None
        results = []
        last_call: dict[str, float] = {}
        for term in search_terms(ws):
            for source in enabled:
                if source in SINGLE_TOKEN_SOURCES and " " in term.strip():
                    continue
                gap = POLITE_SECONDS.get(source, DEFAULT_POLITE_SECONDS)
                wait = last_call.get(source, 0.0) + gap - time.monotonic()
                if wait > 0:
                    sleep(wait)
                results.append(run_one(db_path, source, term, config_dir, since=since, ws=ws))
                last_call[source] = time.monotonic()
        ws.set_setting("last_collection_at", datetime.now(timezone.utc).isoformat())
        return results
    finally:
        ws.close()


class AutoScheduler:
    """Background collection + alert evaluation for `echowatch serve`.

    Reads its switch and interval from workspace settings on every tick,
    so toggling it in the dashboard takes effect without a restart.
    """

    TICK_SECONDS = 30

    def __init__(self, db_path: str, config_dir: str = "configs") -> None:
        self.db_path, self.config_dir = db_path, config_dir
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="echowatch-scheduler", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def due(self, now: datetime | None = None) -> bool:
        ws = Workspace(self.db_path)
        try:
            if ws.get_setting("auto_collect", "0") != "1":
                return False
            interval = int(ws.get_setting("collect_interval_minutes", "60") or 60)
            last = ws.get_setting("last_collection_at", "")
        finally:
            ws.close()
        if not last:
            return True
        now = now or datetime.now(timezone.utc)
        return now - datetime.fromisoformat(last) >= timedelta(minutes=max(interval, 5))

    def run_round(self) -> None:
        from . import alerting

        collect_subscriptions(self.db_path, self.config_dir)
        store = Store(self.db_path)
        try:
            items = store.fetch_all()
        finally:
            store.close()
        ws = Workspace(self.db_path)
        try:
            alerting.evaluate(items, ws)
            retention = ws.get_setting("retention_days", "")
            if retention.isdigit() and int(retention) >= 1:
                n = ws.prune(int(retention))
                if n:
                    ws.audit("scheduler", "prune", f"older than {retention}d: {n} deleted")
        finally:
            ws.close()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if self.due():
                    self.run_round()
            except Exception:  # noqa: BLE001 - the loop must survive any single round
                time.sleep(self.TICK_SECONDS)
            self._stop.wait(self.TICK_SECONDS)
