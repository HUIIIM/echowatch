#!/usr/bin/env python3
"""Gate a demo snapshot before it is baked into / mounted by the sandbox.

    python3 check_snapshot.py /path/to/demo.db [--min-items 1] [--max-mb 64]

Read-only (sqlite mode=ro), stdlib only, no echowatch import, prints counts
and setting *names* -- never a secret value. Exit 0 = ship it, 1 = do not.

Why each check exists (HUIIIM/echowatch main 5c23573, 2026-12-07):
* users / api_tokens == 0 -- SANDBOX_CLOSED only gates writes; GET /settings
  injects actions.account_context, so an account or token row in the snapshot
  is a display surface. (Tables are `users`/`api_tokens`, accounts.py -- not
  `accounts`/`tokens` as two planning docs called them.)
* settings.auto_collect != 1 -- the sandbox entrypoint must not run a
  scheduler at all, but a snapshot that asks to collect is one wrong
  entrypoint away from unattended egress. deploy/demo-start.sh sets it to 1.
* settings.live_searches absent/0 -- the 3-per-box quota is a setting in the
  box DB; a snapshot carrying a spent counter ships every visitor a dead
  live search.
* settings.session_secret absent -- web.app._session_secret generates and
  stores one per database when ECHOWATCH_SESSION_SECRET is unset. A baked-in
  one is a published signing key shared by every copy.
* alert_rules with a webhook_url == 0 -- /alerts/check and /alerts/rules/test
  are closed, but a real webhook URL in a public snapshot is a credential
  leak on its own. Only the count is printed.
* items >= --min-items, and size reported against the box budget:
  SandboxDispatcher computes max_boxes once at startup as
  min(40, ECHOWATCH_SANDBOX_DISK_MB // copy_bytes) and never re-checks growth,
  so the snapshot size decides how many visitors fit. This prints that number
  for the default 256 MB budget so nobody discovers it in production.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("db")
    ap.add_argument("--min-items", type=int, default=1)
    ap.add_argument("--disk-mb", type=int, default=256, help="ECHOWATCH_SANDBOX_DISK_MB")
    ap.add_argument("--max-boxes", type=int, default=40)
    args = ap.parse_args()

    path = Path(args.db)
    if not path.is_file():
        print(f"FAIL snapshot missing: {path}")
        return 1
    size = path.stat().st_size
    briefs = path.parent / "briefs"
    copy_bytes = size + (sum(p.stat().st_size for p in briefs.rglob("*") if p.is_file())
                         if briefs.is_dir() else 0)

    conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    failures: list[str] = []
    try:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}

        def count(table: str, where: str = "") -> int:
            if table not in tables:
                return 0
            return conn.execute(f"SELECT COUNT(*) FROM {table} {where}").fetchone()[0]

        items = count("items")
        print(f"items={items} size_bytes={size} copy_bytes={copy_bytes} "
              f"boxes_that_fit={max(1, min(args.max_boxes, args.disk_mb * 1024 * 1024 // max(copy_bytes, 1)))}"
              f" (budget {args.disk_mb} MB, cap {args.max_boxes})")
        if items < args.min_items:
            failures.append(f"items {items} < --min-items {args.min_items}")

        for table in ("users", "api_tokens"):
            n = count(table)
            print(f"{table}={n}" + ("" if table in tables else " (table absent)"))
            if n:
                failures.append(f"{table} has {n} row(s); a public snapshot must carry none")

        hooks = count("alert_rules", "WHERE COALESCE(webhook_url,'') <> ''") \
            if "alert_rules" in tables else 0
        signed = count("alert_rules", "WHERE COALESCE(secret,'') <> ''") \
            if "alert_rules" in tables else 0
        print(f"alert_rules_with_webhook_url={hooks} alert_rules_with_signing_value={signed}")
        if hooks or signed:
            failures.append(f"alert rules carry credentials (webhook_url x{hooks}, signing value x{signed})")

        settings = {}
        if "settings" in tables:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(settings)")]
            key, val = cols[0], cols[1]
            settings = dict(conn.execute(f"SELECT {key}, {val} FROM settings"))
        print(f"setting_names={sorted(settings)}")
        if str(settings.get("auto_collect", "0")) == "1":
            failures.append("settings.auto_collect=1")
        if str(settings.get("live_searches", "0") or "0") != "0":
            failures.append(f"settings.live_searches={settings['live_searches']} (visitors inherit it)")
        if settings.get("session_secret"):
            failures.append("settings.session_secret is baked in (value not printed)")
    finally:
        conn.close()

    for f in failures:
        print(f"FAIL {f}")
    print("RESULT " + ("FAIL" if failures else "PASS"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
