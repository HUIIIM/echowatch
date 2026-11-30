"""EchoWatch command line (`echowatch`, alias `listen`).

Usage:
    echowatch serve [--host 127.0.0.1] [--port 8321]     # web dashboard
    echowatch fetch --source hn --keyword "AI agent"
    echowatch fetch --source techcrunch --keyword "AI"
    echowatch list --source hn
    echowatch sources
    echowatch stats
    echowatch subs add --name Acme --any "Acme, Acme AI" --exclude "anvil"
    echowatch subs list
    echowatch settings set auto_collect 1   # headless setup (containers, scripts)
    echowatch users add --email ops@acme.com # first account = admin; sign-in turns on
    echowatch tokens create --email ops@acme.com --name agent --scope read
    echowatch alerts check            # cron: every 15 minutes
    echowatch ai-answers --scope Acme   # needs ECHOWATCH_LLM_API_KEY
    echowatch collect                 # one round: enabled sources x subscriptions
    echowatch import --csv export.csv --source brandwatch
    echowatch prune --days 365        # retention
    echowatch brief --keyword Acme --period 7d --format html
    echowatch backup --to backups/echowatch-$(date +%F).db
    echowatch version

`python -m echowatch.cli ...` works identically. Full reference:
docs/cli.md.

Sources come from two places that coexist: code collectors (one module
per source under echowatch/collectors/) and config sources — one TOML
file per source in the configs directory (default ./configs, override
with --configs). A config source is shadowed by a code collector of the
same name. See configs/README.md for the config format.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

from .collect import COLLECTORS, resolve_collector
from .collectors.from_config import ConfigError, discover_configs
from .config import DEFAULT_DB_PATH
from .dedupe import hash_dedupe
from .store import Store

DEFAULT_CONFIG_DIR = "configs"


def _resolve_collector(source: str, config_dir: str):
    """Code collectors win; otherwise look the name up in configs/."""
    return resolve_collector(source, config_dir)


def cmd_fetch(args: argparse.Namespace) -> int:
    collector = _resolve_collector(args.source, args.configs)
    if collector is None:
        known = sorted(COLLECTORS)
        try:
            known += sorted(discover_configs(args.configs))
        except ConfigError:
            pass
        print(
            f"source '{args.source}' not found "
            f"(code sources + configs in {args.configs}/; known: {', '.join(known)})"
        )
        return 2
    since = None
    if args.days:
        since = datetime.now(timezone.utc) - timedelta(days=args.days)
    items = collector.fetch(args.keyword, since=since)
    unique = hash_dedupe(items)
    store = Store(args.db)
    inserted, skipped = store.insert_many(unique)
    total = store.count()
    store.close()
    print(
        f"fetched={len(items)} after_dedupe={len(unique)} "
        f"inserted={inserted} skipped_dup={skipped} db_total={total}"
    )
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    store = Store(args.db)
    items = store.fetch_all(source=args.source)
    store.close()
    for item in items[: args.limit]:
        print(f"[{item.source}] {item.title} - {item.url}")
    return 0


def cmd_sources(args: argparse.Namespace) -> int:
    for name in sorted(COLLECTORS):
        print(f"{name}\tkind=code")
    try:
        configs = discover_configs(args.configs)
    except ConfigError as exc:
        print(f"config error: {exc}")
        return 2
    for name in sorted(configs):
        cfg = configs[name]
        shadow = " (shadowed by code collector)" if name in COLLECTORS else ""
        print(
            f"{name}\tkind=config type={cfg.type} "
            f"cadence_minutes={cfg.cadence_minutes} file={cfg.path}{shadow}"
        )
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    store = Store(args.db)
    print(f"total items in {args.db}: {store.count()}")
    store.close()
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    try:
        from .web.app import run
    except RuntimeError as exc:  # pragma: no cover - web group missing
        print(exc)
        return 2
    run(host=args.host, port=args.port, db_path=args.db, config_dir=args.configs)
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    """Consistent online copy via SQLite's backup API (safe while serving)."""
    import sqlite3
    from pathlib import Path

    src_path = Path(args.db)
    if not src_path.exists():
        print(f"error: no database at {src_path}")
        return 2
    dest = Path(args.to)
    if dest.exists() and not args.force:
        print(f"error: {dest} exists (use --force to overwrite)")
        return 2
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(src_path))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
        (ok,) = dst.execute("PRAGMA integrity_check").fetchone()
    finally:
        dst.close()
        src.close()
    print(f"backup {src_path} -> {dest} ({dest.stat().st_size:,} bytes, integrity={ok})")
    return 0 if ok == "ok" else 1


def cmd_brief(args: argparse.Namespace) -> int:
    """Render a brief to <db dir>/briefs/ (listed on the dashboard's Briefs page)."""
    import re
    from pathlib import Path

    from .report import weekly

    fmt = "html" if args.format == "html" else "markdown"
    store = Store(args.db)
    try:
        text = weekly.render_brief(store, args.keyword, period=args.period, fmt=fmt)
    except ValueError as exc:
        print(f"error: {exc}")
        return 2
    finally:
        store.close()
    out_dir = Path(args.out) if args.out else Path(args.db).resolve().parent / "briefs"
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", args.keyword).strip("-") or "all"
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = out_dir / f"brief-{slug}-{args.period}-{stamp}.{'html' if fmt == 'html' else 'md'}"
    path.write_text(text, encoding="utf-8")
    print(f"wrote {path} ({len(text):,} chars)")
    return 0


def cmd_collect(args: argparse.Namespace) -> int:
    """One round: every enabled source x every subscription's terms."""
    from .collect import collect_subscriptions
    from .workspace import Workspace

    results = collect_subscriptions(args.db, args.configs, days=args.days)
    if not results:
        print("nothing to collect: add a subscription first (echowatch subs add ...)")
        return 2
    for r in results:
        status = f"error={r['error']}" if r["error"] else f"fetched={r['fetched']} inserted={r['inserted']}"
        print(f"{r['source']}\t{r['keyword']}\t{status}")
    ws = Workspace(args.db)
    try:
        ws.audit("cli", "collect", f"{len(results)} runs, {sum(r['inserted'] for r in results)} new")
    finally:
        ws.close()
    return 1 if all(r["error"] for r in results) else 0


def cmd_prune(args: argparse.Namespace) -> int:
    from .workspace import Workspace

    ws = Workspace(args.db)
    try:
        n = ws.prune(args.days)
        ws.audit("cli", "prune", f"older than {args.days}d: {n} deleted")
    except ValueError as exc:
        print(f"error: {exc}")
        return 2
    finally:
        ws.close()
    print(f"deleted {n} mentions older than {args.days} days")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    from pathlib import Path

    from .importer import import_csv
    from .workspace import Workspace

    path = Path(args.csv)
    if not path.is_file():
        print(f"error: no file {path}")
        return 2
    try:
        report = import_csv(args.db, path.read_text(encoding="utf-8-sig", errors="replace"),
                            default_source=args.source, label=path.name)
    except ValueError as exc:
        print(f"error: {exc}")
        return 2
    ws = Workspace(args.db)
    try:
        ws.audit("cli", "import", f"{path.name}: {report['inserted']} new of {report['parsed']}")
    finally:
        ws.close()
    print(f"rows={report['rows']} parsed={report['parsed']} inserted={report['inserted']} "
          f"duplicates={report['duplicates']} skipped={report['skipped']} columns={report['columns']}")
    return 0


def cmd_version(args: argparse.Namespace) -> int:
    from . import __version__
    from .web.views import CALIBER_VERSION

    print(f"EchoWatch {__version__} (caliber {CALIBER_VERSION}, db {args.db})")
    return 0


def cmd_subs(args: argparse.Namespace) -> int:
    from .workspace import Subscription, Workspace, split_terms

    ws = Workspace(args.db)
    try:
        if args.action == "add":
            try:
                sub = ws.save_subscription(Subscription(
                    id=None, name=args.name, any_terms=split_terms(args.any),
                    all_terms=split_terms(args.all), exclude_terms=split_terms(args.exclude),
                    sources=split_terms(args.sources),
                ))
            except ValueError as exc:
                print(f"error: {exc}")
                return 2
            except sqlite3.IntegrityError:
                print(f"error: a subscription named {args.name!r} already exists")
                return 2
            print(f"saved #{sub.id} {sub.name}: {sub.describe()}")
        else:
            for sub in ws.subscriptions():
                print(f"#{sub.id}\t{sub.name}\t{sub.describe()}")
        return 0
    finally:
        ws.close()


#: Workspace settings the CLI may set (the same ones the dashboard writes), with validators.
SETTINGS = {
    "auto_collect": lambda v: v in ("0", "1"),
    "collect_interval_minutes": lambda v: v.isdigit() and 5 <= int(v) <= 1440,
    "retention_days": lambda v: v == "" or (v.isdigit() and int(v) >= 1),
    "display_tz": lambda v: _known_tz(v),
}


def _known_tz(name: str) -> bool:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    if name == "UTC":
        return True
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def cmd_settings(args: argparse.Namespace) -> int:
    """Headless setup: the workspace settings the dashboard writes, from scripts and containers."""
    from .workspace import Workspace

    ws = Workspace(args.db)
    try:
        if args.action == "set":
            if args.key not in SETTINGS:
                print(f"error: unknown setting {args.key!r}; one of: {', '.join(SETTINGS)}")
                return 2
            if not SETTINGS[args.key](args.value):
                print(f"error: invalid value {args.value!r} for {args.key}")
                return 2
            ws.set_setting(args.key, args.value)
            ws.audit("cli", "settings.set", f"{args.key}={args.value}")
            print(f"{args.key}={args.value}")
        else:
            for key in SETTINGS:
                print(f"{key}={ws.get_setting(key)}")
        return 0
    finally:
        ws.close()


def cmd_users(args: argparse.Namespace) -> int:
    """People and roles, headless (first admin on a server, scripted onboarding)."""
    import getpass
    import os

    from .workspace import Workspace

    ws = Workspace(args.db)
    try:
        accounts = ws.accounts()
        if args.action == "list":
            for u in accounts.users():
                state = "disabled" if u.disabled else "active"
                print(f"#{u.id}\t{u.email}\t{u.role}\t{state}\tlast sign-in {u.last_login_at or '-'}")
            if not accounts.count():
                print("no accounts: the dashboard is open (single-user mode)")
            return 0
        if not args.email:
            print("error: --email is required")
            return 2
        password = os.environ.get("ECHOWATCH_NEW_PASSWORD") or (
            getpass.getpass("password (10+ characters): ") if args.action == "add" or args.reset_password else None)
        try:
            if args.action == "add":
                role = "admin" if not accounts.count() else args.role
                user = accounts.create(args.email, password or "", role=role, name=args.name)
                ws.audit("cli", "users.add", f"{user.email} role={user.role}")
                print(f"added #{user.id} {user.email} ({user.role})")
            else:
                user = accounts.by_email(args.email)
                if user is None:
                    print(f"error: no account {args.email}")
                    return 2
                disabled = {"disable": True, "enable": False}.get(args.action)
                user = accounts.update(user.id, role=args.role if args.action == "set" else None,
                                       disabled=disabled, password=password if args.reset_password else None)
                ws.audit("cli", f"users.{args.action}", f"{user.email} role={user.role} disabled={user.disabled}")
                print(f"#{user.id} {user.email}: role={user.role} disabled={user.disabled}")
        except ValueError as exc:
            print(f"error: {exc}")
            return 2
        return 0
    finally:
        ws.close()


def cmd_tokens(args: argparse.Namespace) -> int:
    """Personal API tokens. The token is printed once; only its hash is stored."""
    from .workspace import Workspace

    ws = Workspace(args.db)
    try:
        accounts = ws.accounts()
        if args.action == "list":
            emails = {u.id: u.email for u in accounts.users()}
            for t in accounts.tokens():
                state = "revoked" if t.revoked else "active"
                print(f"#{t.id}\t{t.prefix}...\t{emails.get(t.user_id, t.user_id)}\t{t.scope}\t{t.name}\t{state}"
                      f"\tlast used {t.last_used_at or '-'}")
            return 0
        try:
            if args.action == "create":
                user = accounts.by_email(args.email or "")
                if user is None:
                    print("error: --email must name an existing account (echowatch users add first)")
                    return 2
                plain, token = accounts.create_token(user.id, args.name, scope=args.scope)
                ws.audit("cli", "tokens.create", f"{user.email} {token.prefix} scope={token.scope}")
                print(plain)
                print(f"# token #{token.id} for {user.email}, scope {token.scope}: shown once, store it now",
                      file=sys.stderr)
            else:
                accounts.revoke_token(int(args.id))
                ws.audit("cli", "tokens.revoke", f"#{args.id}")
                print(f"revoked #{args.id}")
        except (ValueError, TypeError) as exc:
            print(f"error: {exc}")
            return 2
        return 0
    finally:
        ws.close()


def cmd_alerts(args: argparse.Namespace) -> int:
    from . import alerting
    from .workspace import Workspace

    store = Store(args.db)
    try:
        items = store.fetch_all()
    finally:
        store.close()
    ws = Workspace(args.db)
    try:
        outcomes = alerting.evaluate(items, ws, deliver=not args.dry_run, base_url=args.base_url)
    finally:
        ws.close()
    for o in outcomes:
        print(f"rule #{o.rule_id}\t{o.scope}\t{o.level}\t{o.outcome}\t{o.detail}")
    if not outcomes:
        print("no enabled alert rules")
    return 1 if any(o.outcome == "failed" for o in outcomes) else 0


def cmd_audit(args: argparse.Namespace) -> int:
    """verify: recompute the hash chain (exit 1 when broken). head: the newest entry's hash as JSON -
    append it daily to a record outside this machine (a git repo, a ticket, an e-mail) to anchor it."""
    import json

    from .workspace import Workspace

    ws = Workspace(args.db)
    try:
        if args.action == "head":
            print(json.dumps(ws.audit_head() or {}, ensure_ascii=False))
            return 0
        result = ws.verify_audit()
    finally:
        ws.close()
    if result["ok"]:
        print(f"audit chain intact: {result['entries']} entries")
        return 0
    print(f"audit chain BROKEN at entry #{result['first_bad_id']}: {result['reason']}")
    return 1


def cmd_ai_answers(args: argparse.Namespace) -> int:
    from . import ai_answers
    from .analysis import llm as llm_layer

    if not llm_layer.llm_available():
        print("ECHOWATCH_LLM_API_KEY is not set: nothing asked, nothing stored "
              "(answers are never made up).")
        return 2
    models = [m.strip() for m in args.models.split(",") if m.strip()] or None
    stored, failed, model = ai_answers.ask(args.db, args.scope, models=models)
    print(f"scope={args.scope} models={model} stored={stored} failed={failed} "
          f"(re-runs on the same day add nothing)")
    return 1 if failed and not stored else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="echowatch",
        description="EchoWatch - the open-source listening system your AI agent can call.",
    )
    parser.add_argument("--db", default=DEFAULT_DB_PATH, help="SQLite db path")
    parser.add_argument(
        "--configs",
        default=DEFAULT_CONFIG_DIR,
        help="directory holding TOML source configs (default: configs)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="fetch mentions from a source")
    p_fetch.add_argument("--source", default="hn")
    p_fetch.add_argument("--keyword", required=True)
    p_fetch.add_argument("--days", type=int, default=0, help="only newer than N days")
    p_fetch.set_defaults(func=cmd_fetch)

    p_list = sub.add_parser("list", help="list stored mentions")
    p_list.add_argument("--source", default=None)
    p_list.add_argument("--limit", type=int, default=20)
    p_list.set_defaults(func=cmd_list)

    p_sources = sub.add_parser("sources", help="list code + config sources")
    p_sources.set_defaults(func=cmd_sources)

    p_stats = sub.add_parser("stats", help="show db stats")
    p_stats.set_defaults(func=cmd_stats)

    p_serve = sub.add_parser("serve", help="run the web dashboard")
    p_serve.add_argument("--host", default="127.0.0.1", help="bind address (0.0.0.0 inside containers)")
    p_serve.add_argument("--port", type=int, default=8321)
    p_serve.set_defaults(func=cmd_serve)

    p_backup = sub.add_parser("backup", help="consistent online copy of the database")
    p_backup.add_argument("--to", required=True, help="destination file")
    p_backup.add_argument("--force", action="store_true", help="overwrite an existing destination")
    p_backup.set_defaults(func=cmd_backup)

    p_brief = sub.add_parser("brief", help="render a periodic brief file (Markdown or HTML)")
    p_brief.add_argument("--keyword", required=True)
    p_brief.add_argument("--period", default="7d", help="e.g. 24h, 7d, 30d")
    p_brief.add_argument("--format", choices=["md", "html"], default="html")
    p_brief.add_argument("--out", default="", help="directory (default: briefs/ next to the database)")
    p_brief.set_defaults(func=cmd_brief)

    p_collect = sub.add_parser("collect", help="one round: enabled sources x subscription terms")
    p_collect.add_argument("--days", type=int, default=2, help="only mentions newer than N days (0 = all)")
    p_collect.set_defaults(func=cmd_collect)

    p_prune = sub.add_parser("prune", help="delete mentions older than N days (retention)")
    p_prune.add_argument("--days", type=int, required=True)
    p_prune.set_defaults(func=cmd_prune)

    p_import = sub.add_parser("import", help="import mentions from a CSV export")
    p_import.add_argument("--csv", required=True, help="CSV file (columns recognized by name)")
    p_import.add_argument("--source", default="import", help="source name when the CSV has none")
    p_import.set_defaults(func=cmd_import)

    p_version = sub.add_parser("version", help="print version and caliber version")
    p_version.set_defaults(func=cmd_version)

    p_subs = sub.add_parser("subs", help="manage subscriptions (structured queries)")
    p_subs.add_argument("action", choices=["list", "add"])
    p_subs.add_argument("--name", default="")
    p_subs.add_argument("--any", default="", help="any-of terms, comma separated")
    p_subs.add_argument("--all", default="", help="must-have terms, comma separated")
    p_subs.add_argument("--exclude", default="", help="excluded terms, comma separated")
    p_subs.add_argument("--sources", default="", help="limit to sources, comma separated")
    p_subs.set_defaults(func=cmd_subs)

    p_settings = sub.add_parser("settings", help="show or set workspace settings (auto-collect, interval, ...)")
    p_settings.add_argument("action", choices=["list", "set"])
    p_settings.add_argument("key", nargs="?", default="")
    p_settings.add_argument("value", nargs="?", default="")
    p_settings.set_defaults(func=cmd_settings)

    p_users = sub.add_parser("users", help="people and roles (viewer / editor / admin)")
    p_users.add_argument("action", choices=["list", "add", "set", "disable", "enable"])
    p_users.add_argument("--email", default="")
    p_users.add_argument("--name", default="")
    p_users.add_argument("--role", default="editor", choices=["viewer", "editor", "admin"])
    p_users.add_argument("--reset-password", action="store_true",
                         help="set a new password (prompted, or ECHOWATCH_NEW_PASSWORD)")
    p_users.set_defaults(func=cmd_users)

    p_tokens = sub.add_parser("tokens", help="personal API tokens (shown once, stored hashed)")
    p_tokens.add_argument("action", choices=["list", "create", "revoke"])
    p_tokens.add_argument("--email", default="", help="owner of the new token")
    p_tokens.add_argument("--name", default="", help="what uses the token")
    p_tokens.add_argument("--scope", default="read", choices=["read", "write"])
    p_tokens.add_argument("--id", default="", help="token id to revoke")
    p_tokens.set_defaults(func=cmd_tokens)

    p_alerts = sub.add_parser("alerts", help="evaluate alert rules")
    p_alerts.add_argument("action", choices=["check"])
    p_alerts.add_argument("--dry-run", action="store_true", help="evaluate and log, send nothing")
    p_alerts.add_argument("--base-url", default="", help="dashboard URL for links in messages")
    p_alerts.set_defaults(func=cmd_alerts)

    p_audit = sub.add_parser("audit", help="verify the tamper-evident audit log, or print its head hash")
    p_audit.add_argument("action", choices=["verify", "head"])
    p_audit.set_defaults(func=cmd_audit)

    p_ai = sub.add_parser("ai-answers", help="snapshot what the configured LLM says about a scope")
    p_ai.add_argument("--scope", required=True, help="brand / subscription name to ask about")
    p_ai.add_argument("--models", default="", help="comma-separated model ids (default: ECHOWATCH_LLM_MODELS "
                      "or ECHOWATCH_LLM_MODEL); e.g. several engines behind one OpenAI-compatible router")
    p_ai.set_defaults(func=cmd_ai_answers)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
