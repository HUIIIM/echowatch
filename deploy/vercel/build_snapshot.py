"""Vercel build step for the public demo: collect once, ship a read-only snapshot.

Serverless functions cannot run EchoWatch's background scheduler, and the demo
is read-only anyway, so each deployment carries a fresh snapshot instead:
this script (the project's buildCommand) seeds the demo subscriptions,
runs one collection round against the live public sources and writes
deploy/vercel/demo.db, which api/index.py serves. Redeploying refreshes it.

A round only reaches back two days, so on its own every build would start
with two days of history. With ECHOWATCH_SNAPSHOT_FROM (the live demo's
address) and ECHOWATCH_SNAPSHOT_TOKEN set, the build first reads the
previous snapshot's mentions back from that deployment (GET /_demo/snapshot,
see api/index.py) and keeps the last KEEP_DAYS days of them, so daily
rebuilds add up to a real 30-day history. Reading back is best effort: if
it fails, the build starts empty as before.

Needs Python 3.11+ (tomllib) and no third-party packages; collection
failures are logged and never fail the build - a source that is down just
contributes nothing to this snapshot.
"""

from __future__ import annotations

import gzip
import json
import os
import sqlite3
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from echowatch.collect import collect_subscriptions  # noqa: E402
from echowatch.store import REPEAT_MIN_CHARS, Store, repeat_text  # noqa: E402
from echowatch.workspace import Subscription, Workspace, split_terms  # noqa: E402

OUT = ROOT / "deploy" / "vercel" / "demo.db"
KEEP_DAYS = 31  # the dashboard's longest window is 30 days
COLUMNS = "source, external_id, content_hash, title, url, author, text, published_at, fetched_at, raw_json"
DEFAULT_SUBS = "Claude=Claude, Anthropic; OpenAI=OpenAI, ChatGPT; MCP=Model Context Protocol, MCP server"


def _when(row: list) -> datetime:
    stamp = datetime.fromisoformat(row[8] or row[9])  # published, else fetched
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def carry_over(base: str, token: str) -> int:
    """Copy the previous snapshot's recent mentions into OUT; returns how many were kept."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)
    conn = sqlite3.connect(OUT)
    kept, after = 0, 0
    posted: set[tuple[str, str, str]] = set()  # (source, author, text): an author's repeats stay out (store.is_repeat)
    try:
        while True:
            req = urllib.request.Request(f"{base.rstrip('/')}/_demo/snapshot?after={after}",
                                         headers={"Authorization": f"Bearer {token}",
                                                  "User-Agent": "echowatch-demo-build"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                rows = [json.loads(line) for line in gzip.decompress(resp.read()).splitlines() if line]
            if not rows:
                break
            after = rows[-1][0]
            recent = []
            for r in rows:
                if _when(r) < cutoff:
                    continue
                text = repeat_text(r[4], r[7])  # title, else the post text
                if r[6] and len(text) >= REPEAT_MIN_CHARS:
                    if (r[1], r[6], text) in posted:
                        continue
                    posted.add((r[1], r[6], text))
                recent.append(r[1:])
            cur = conn.executemany(f"INSERT OR IGNORE INTO items ({COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                   recent)
            kept += cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return kept


def main() -> int:
    OUT.unlink(missing_ok=True)
    ws = Workspace(str(OUT))
    try:
        for chunk in os.environ.get("ECHOWATCH_DEMO_SUBS", DEFAULT_SUBS).split(";"):
            name, _, terms = chunk.partition("=")
            if name.strip() and terms.strip():
                ws.save_subscription(Subscription(None, name.strip(), split_terms(terms)))
        ws.set_setting("display_tz", os.environ.get("ECHOWATCH_TZ", "Asia/Shanghai"))
    finally:
        ws.close()
    base, token = os.environ.get("ECHOWATCH_SNAPSHOT_FROM", ""), os.environ.get("ECHOWATCH_SNAPSHOT_TOKEN", "")
    if base and token:
        Store(str(OUT)).close()  # creates the items table
        try:
            print(f"demo snapshot: carried over {carry_over(base, token)} mentions from {base}")
        except Exception as exc:  # noqa: BLE001 - no history is a worse demo, not a failed build
            print(f"demo snapshot: no carry-over ({type(exc).__name__}: {exc}); starting empty")
    collect_subscriptions(str(OUT), str(ROOT / "configs"))
    store = Store(str(OUT))
    try:
        n = store.count()
    finally:
        store.close()
    print(f"demo snapshot: {n} mentions -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
