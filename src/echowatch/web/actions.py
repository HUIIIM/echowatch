"""Form actions (POST): every write the dashboard can make.

Each action is a plain function (db_path, form) -> redirect target,
where `form` is the decoded application/x-www-form-urlencoded body as
{name: last value}. Actions validate their own input, never raise to
the caller (ValueError becomes a flash message on the redirect), and
redirect back with a `msg` query param - post/redirect/get, so a
browser refresh never re-submits.

Redirect targets are always same-site paths: a `back` field is honored
only when it starts with "/" and not "//", so a forged form cannot
bounce the operator to another origin.
"""

from __future__ import annotations

import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .. import alerting
from ..store import Store
from ..workspace import AlertRule, Subscription, Workspace, split_terms


def _safe_back(form: dict, default: str) -> str:
    back = form.get("back", "") or default
    if not back.startswith("/") or back.startswith("//"):
        return default
    return back


def _with_msg(path: str, msg: str) -> str:
    parts = urlsplit(path)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != "msg"]
    if msg:
        query.append(("msg", msg))
    return urlunsplit(("", "", parts.path, urlencode(query), ""))


def _opt_int(value: str | None, lo: int, hi: int) -> int | None:
    if value in (None, ""):
        return None
    n = int(value)
    if not lo <= n <= hi:
        raise ValueError(f"value {n} outside {lo}-{hi}")
    return n


def save_subscription(db_path: str, form: dict) -> str:
    ws = Workspace(db_path)
    try:
        sub = Subscription(
            id=int(form["id"]) if form.get("id") else None,
            name=form.get("name", "").strip(),
            any_terms=split_terms(form.get("any_terms", "")),
            all_terms=split_terms(form.get("all_terms", "")),
            exclude_terms=split_terms(form.get("exclude_terms", "")),
            sources=[v for k, v in form.items() if k.startswith("src_") and v],
        )
        ws.save_subscription(sub)
        return _with_msg("/subscriptions", "saved")
    except ValueError as exc:
        return _with_msg("/subscriptions", f"error: {exc}")
    except sqlite3.IntegrityError:
        return _with_msg("/subscriptions", "error: a subscription with this name already exists")
    finally:
        ws.close()


def delete_subscription(db_path: str, form: dict) -> str:
    ws = Workspace(db_path)
    try:
        ws.delete_subscription(int(form["id"]))
        return _with_msg("/subscriptions", "deleted")
    except (KeyError, ValueError) as exc:
        return _with_msg("/subscriptions", f"error: {exc}")
    finally:
        ws.close()


def triage(db_path: str, form: dict) -> str:
    back = _safe_back(form, "/mentions")
    ws = Workspace(db_path)
    try:
        key = form.get("key", "")
        if ":" not in key:
            raise ValueError("bad mention key")
        tags = split_terms(form["tags"]) if "tags" in form else None
        note = form["note"].strip() if "note" in form else None
        ws.set_triage(key, status=form.get("status") or None, tags=tags, note=note)
        return _with_msg(back, "")
    except ValueError as exc:
        return _with_msg(back, f"error: {exc}")
    finally:
        ws.close()


def bulk_triage(db_path: str, form: dict) -> str:
    """Apply one status to every checked mention (inbox zero in one click)."""
    back = _safe_back(form, "/mentions")
    status = form.get("status", "")
    keys = [v for k, v in form.items() if k.startswith("k_") and ":" in v]
    ws = Workspace(db_path)
    try:
        for key in keys:
            ws.set_triage(key, status=status)
        return _with_msg(back, f"updated {len(keys)}")
    except ValueError as exc:
        return _with_msg(back, f"error: {exc}")
    finally:
        ws.close()


def add_mute(db_path: str, form: dict) -> str:
    back = _safe_back(form, "/settings")
    ws = Workspace(db_path)
    try:
        ws.add_mute(form.get("kind", ""), form.get("value", ""))
        return _with_msg(back, "muted")
    except ValueError as exc:
        return _with_msg(back, f"error: {exc}")
    finally:
        ws.close()


def save_view(db_path: str, form: dict) -> str:
    """Name the mentions page's current filters so they open in one click."""
    params = {k: form.get(k, "") for k in Workspace.VIEW_PARAMS}
    back = "/mentions?" + urlencode({k: v for k, v in params.items() if v})
    ws = Workspace(db_path)
    try:
        ws.save_view(form.get("name", ""), params)
        return _with_msg(back, "view saved")
    except ValueError as exc:
        return _with_msg(back, f"error: {exc}")
    finally:
        ws.close()


def delete_view(db_path: str, form: dict) -> str:
    ws = Workspace(db_path)
    try:
        ws.delete_view(int(form.get("id") or 0))
    finally:
        ws.close()
    return _with_msg(_safe_back(form, "/mentions"), "deleted")


def remove_mute(db_path: str, form: dict) -> str:
    ws = Workspace(db_path)
    try:
        ws.remove_mute(int(form["id"]))
        return _with_msg("/settings", "unmuted")
    except (KeyError, ValueError) as exc:
        return _with_msg("/settings", f"error: {exc}")
    finally:
        ws.close()


def save_alert_rule(db_path: str, form: dict) -> str:
    ws = Workspace(db_path)
    try:
        url = form.get("webhook_url", "").strip()
        fmt = form.get("payload_format", "auto")
        if fmt == "auto":
            fmt = alerting.detect_format(url)
        alerting.validate_target(url, fmt)
        rule = AlertRule(
            id=int(form["id"]) if form.get("id") else None,
            subscription_id=int(form["subscription_id"]) if form.get("subscription_id") else None,
            min_level=form.get("min_level", "elevated"),
            webhook_url=url,
            payload_format=fmt,
            secret=form.get("secret", ""),
            quiet_start=_opt_int(form.get("quiet_start"), 0, 23),
            quiet_end=_opt_int(form.get("quiet_end"), 0, 23),
            weekend_mute=form.get("weekend_mute") == "1",
            tz_offset_hours=float(form.get("tz_offset_hours") or 0),
            enabled=form.get("enabled", "1") == "1",
        )
        if not -12 <= rule.tz_offset_hours <= 14:
            raise ValueError("UTC offset must be between -12 and +14")
        ws.save_alert_rule(rule)
        return _with_msg("/alerts", "saved")
    except ValueError as exc:
        return _with_msg("/alerts", f"error: {exc}")
    finally:
        ws.close()


def delete_alert_rule(db_path: str, form: dict) -> str:
    ws = Workspace(db_path)
    try:
        ws.delete_alert_rule(int(form["id"]))
        return _with_msg("/alerts", "deleted")
    except (KeyError, ValueError) as exc:
        return _with_msg("/alerts", f"error: {exc}")
    finally:
        ws.close()


def check_alerts(db_path: str, form: dict, post=None) -> str:
    """Evaluate every rule now (same path as `listen alerts check`)."""
    store = Store(db_path)
    try:
        items = store.fetch_all()
    finally:
        store.close()
    ws = Workspace(db_path)
    try:
        kwargs = {"post": post} if post else {}
        outcomes = alerting.evaluate(items, ws, now=datetime.now(timezone.utc), **kwargs)
        fired = sum(1 for o in outcomes if o.outcome != "below_level")
        return _with_msg("/alerts", f"checked {len(outcomes)} rules, {fired} logged")
    finally:
        ws.close()


def test_alert_rule(db_path: str, form: dict, post=None, send_email=None) -> str:
    """Send a TEST digest over one rule's channel right now and report the result."""
    store = Store(db_path)
    try:
        items = store.fetch_all()
    finally:
        store.close()
    ws = Workspace(db_path)
    try:
        kwargs = {k: v for k, v in (("post", post), ("send_email", send_email)) if v}
        out = alerting.send_test(items, ws, int(form.get("id") or 0), **kwargs)
        if out.outcome == "test_ok":
            return _with_msg("/alerts", f"test sent ({out.detail})")
        return _with_msg("/alerts", f"error: test failed - {out.detail}")
    except ValueError as exc:
        return _with_msg("/alerts", f"error: {exc}")
    finally:
        ws.close()


# ---- people & API tokens --------------------------------------------------

#: Freshly created tokens awaiting their one-time display: nonce -> (user id, token, expiry).
REVEAL: dict[str, tuple[int, str, float]] = {}
REVEAL_SECONDS = 300


def _people_back(msg: str, anchor: str = "people") -> str:
    return _with_msg("/settings", msg) + f"#{anchor}"


def save_user(db_path: str, form: dict, identity=None) -> str:
    """Add a person. The first account is always an admin (it ends open mode)."""
    ws = Workspace(db_path)
    try:
        accounts = ws.accounts()
        first = accounts.count() == 0
        role = "admin" if first else form.get("role", "viewer")
        user = accounts.create(form.get("email", ""), form.get("password", ""), role=role, name=form.get("name", ""))
        if first:
            return _with_msg("/login", f"saved: {user.email} is the first admin - sign in to continue")
        return _people_back("saved")
    except ValueError as exc:
        return _people_back(f"error: {exc}")
    finally:
        ws.close()


def update_user(db_path: str, form: dict, identity=None) -> str:
    ws = Workspace(db_path)
    try:
        uid = int(form.get("id") or 0)
        if identity is not None and identity.user is not None and identity.user.id == uid and form.get("disabled") == "1":
            raise ValueError("you cannot disable your own account")
        ws.accounts().update(
            uid,
            role=form.get("role") or None,
            disabled={"1": True, "0": False}.get(form.get("disabled", "")),
            password=form.get("password") or None,
        )
        return _people_back("saved")
    except ValueError as exc:
        return _people_back(f"error: {exc}")
    finally:
        ws.close()


def create_token(db_path: str, form: dict, identity=None) -> str:
    """Personal API token for the signed-in person; shown once on the next page."""
    user = getattr(identity, "user", None)
    if user is None or user.id == 0:
        return _people_back("error: API tokens belong to a person - add an account and sign in with it first",
                            "tokens")
    scope = form.get("scope", "read")
    if scope == "write" and identity.role == "viewer":
        return _people_back("error: a viewer can only create read tokens", "tokens")
    ws = Workspace(db_path)
    try:
        plain, _token = ws.accounts().create_token(user.id, form.get("name", ""), scope=scope)
    except ValueError as exc:
        return _people_back(f"error: {exc}", "tokens")
    finally:
        ws.close()
    now = time.time()
    for key in [k for k, (_, _, exp) in REVEAL.items() if exp < now]:
        REVEAL.pop(key, None)
    nonce = secrets.token_urlsafe(16)
    REVEAL[nonce] = (user.id, plain, now + REVEAL_SECONDS)
    return f"/settings?{urlencode({'reveal': nonce})}#tokens"


def revoke_token(db_path: str, form: dict, identity=None) -> str:
    ws = Workspace(db_path)
    try:
        accounts = ws.accounts()
        token = accounts.get_token(int(form.get("id") or 0))
        if token is None:
            raise ValueError("no such token")
        mine = identity is not None and identity.user is not None and identity.user.id == token.user_id
        if not mine and getattr(identity, "role", "") != "admin":
            raise ValueError("you can only revoke your own tokens")
        accounts.revoke_token(token.id)
        return _people_back("revoked", "tokens")
    except ValueError as exc:
        return _people_back(f"error: {exc}", "tokens")
    finally:
        ws.close()


def account_context(db_path: str, identity, reveal: str = "") -> dict:
    """Settings-page data for people and tokens, filtered to what this identity may see."""
    ws = Workspace(db_path)
    try:
        accounts = ws.accounts()
        users = accounts.users()
        is_admin = identity.role == "admin"
        uid = identity.user.id if identity.user is not None else None
        tokens = accounts.tokens() if is_admin else (accounts.tokens(uid) if uid else [])
    finally:
        ws.close()
    revealed = ""
    entry = REVEAL.pop(reveal, None) if reveal else None
    if entry and entry[2] >= time.time() and entry[0] == uid:
        revealed = entry[1]
    emails = {u.id: u.email for u in users}
    return {
        "people": users if is_admin else [], "people_count": len(users), "can_manage_people": is_admin,
        "tokens": [{**t.to_dict(), "owner": emails.get(t.user_id, "#" + str(t.user_id))} for t in tokens],
        "revealed_token": revealed, "roles": ("viewer", "editor", "admin"),
    }


def add_annotation(db_path: str, form: dict) -> str:
    back = _safe_back(form, "/")
    ws = Workspace(db_path)
    try:
        ws.add_annotation(form.get("day", ""), form.get("label", ""))
        return _with_msg(back, "annotated")
    except ValueError as exc:
        return _with_msg(back, f"error: {exc}")
    finally:
        ws.close()


def remove_annotation(db_path: str, form: dict) -> str:
    ws = Workspace(db_path)
    try:
        ws.remove_annotation(int(form["id"]))
        return _with_msg("/settings", "removed")
    except (KeyError, ValueError) as exc:
        return _with_msg("/settings", f"error: {exc}")
    finally:
        ws.close()


def _background(name: str, target, *args) -> None:
    """Run a slow job (network collection, LLM calls) off the request thread.

    A failure is logged (structured, with the job name) instead of vanishing
    with the thread."""
    from .. import log as logmod

    def run() -> None:
        try:
            target(*args)
        except Exception:  # noqa: BLE001 - the thread would otherwise die silently
            logmod.get("background").error("background job failed", exc_info=True, extra={"job": name})

    threading.Thread(target=run, name=name, daemon=True).start()


def toggle_source(db_path: str, form: dict) -> str:
    name = form.get("name", "").strip()
    if not name:
        return _with_msg("/sources", "error: missing source name")
    ws = Workspace(db_path)
    try:
        ws.set_source_enabled(name, form.get("enabled") == "1")
        return _with_msg("/sources", "")
    finally:
        ws.close()


def collect_now(db_path: str, form: dict, config_dir: str = "configs") -> str:
    from ..collect import collect_subscriptions

    ws = Workspace(db_path)
    try:
        if not ws.subscriptions():
            return _with_msg("/sources", "error: add a subscription first")
    finally:
        ws.close()
    _background("echowatch-collect", collect_subscriptions, db_path, config_dir)
    return _with_msg("/sources", "collection started")


#: Live web searches each sandbox visitor may run (outbound requests on a public demo).
LIVE_QUOTA = 3


def live_search(db_path: str, form: dict, config_dir: str = "configs") -> str:
    """Search the web now for one word (LIVE_SOURCES) and store the results."""
    from .. import collect
    from .pages import sandbox_mode

    q = " ".join(form.get("q", "").split())[:80]
    back = "/mentions?" + urlencode({"q": q}) if q else "/mentions"
    if not q:
        return _with_msg(back, "error: type a word to search")
    if sandbox_mode():
        ws = Workspace(db_path)
        try:
            used = int(ws.get_setting("live_searches", "0") or 0)
            if used >= LIVE_QUOTA:
                return _with_msg(back, "error: live search limit reached")
            ws.set_setting("live_searches", str(used + 1))
        finally:
            ws.close()
    results = collect.live_search(db_path, q, config_dir)
    found = sum(r["inserted"] for r in results)
    if not found:
        return _with_msg(back, "live search done, nothing new found")
    return _with_msg(back, f"live search done, new mentions: {found}")


def save_schedule(db_path: str, form: dict) -> str:
    ws = Workspace(db_path)
    try:
        interval = int(form.get("collect_interval_minutes") or 60)
        if not 5 <= interval <= 1440:
            raise ValueError("interval must be 5-1440 minutes")
        retention = form.get("retention_days", "").strip()
        if retention and int(retention) < 1:
            raise ValueError("retention must be at least 1 day")
        ws.set_setting("auto_collect", "1" if form.get("auto_collect") == "1" else "0")
        ws.set_setting("collect_interval_minutes", str(interval))
        ws.set_setting("retention_days", retention)
        return _with_msg(_safe_back(form, "/sources"), "saved")
    except ValueError as exc:
        return _with_msg(_safe_back(form, "/sources"), f"error: {exc}")
    finally:
        ws.close()


def save_display(db_path: str, form: dict) -> str:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    name = form.get("display_tz", "").strip() or "UTC"
    try:
        if name != "UTC":
            ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return _with_msg("/settings", f"error: unknown time zone {name[:60]}")
    ws = Workspace(db_path)
    try:
        ws.set_setting("display_tz", name)
        return _with_msg("/settings", "saved")
    finally:
        ws.close()


def run_ai_answers(db_path: str, form: dict) -> str:
    from .. import ai_answers
    from ..analysis import llm as llm_layer

    scope = form.get("scope", "").strip()
    back = "/ai?" + urlencode({"scope": scope}) if scope else "/ai"
    if not scope:
        return _with_msg(back, "error: choose a scope")
    if not llm_layer.llm_available():
        return _with_msg(back, "error: set ECHOWATCH_LLM_API_KEY first - nothing is made up without one")
    _background("echowatch-ai-answers", ai_answers.ask, db_path, scope)
    return _with_msg(back, "snapshot started - refresh in a minute")


def generate_brief(db_path: str, form: dict) -> str:
    import re
    from pathlib import Path

    from ..report import weekly
    from .app import briefs_dir_for

    keyword = form.get("keyword", "").strip()
    period = form.get("period", "7d")
    fmt = "markdown" if form.get("format") == "md" else "html"
    store = Store(db_path)
    try:
        text = weekly.render_brief(store, keyword, period=period, fmt=fmt)
    except ValueError as exc:
        return _with_msg("/briefs", f"error: {exc}")
    finally:
        store.close()
    folder = briefs_dir_for(db_path)
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", keyword).strip("-") or "all"
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    name = f"brief-{slug}-{period}-{stamp}.{'md' if fmt == 'markdown' else 'html'}"
    Path(folder / name).write_text(text, encoding="utf-8")
    return _with_msg("/briefs", f"generated {name}")


def import_csv(db_path: str, form: dict) -> str:
    from ..importer import import_csv as do_import

    text = form.get("csv", "")
    if not text.strip():
        return _with_msg("/sources", "error: paste CSV or choose a file")
    try:
        report = do_import(db_path, text, default_source=(form.get("source") or "import").strip()[:60],
                           label=(form.get("filename") or "dashboard upload")[:120])
    except ValueError as exc:
        return _with_msg("/sources", f"error: {exc}")
    return _with_msg("/sources", f"imported {report['inserted']} new of {report['parsed']} "
                                 f"({report['duplicates']} duplicates, {report['skipped']} skipped)")


def prune_now(db_path: str, form: dict) -> str:
    ws = Workspace(db_path)
    try:
        n = ws.prune(int(form.get("days") or 0))
        return _with_msg("/settings", f"deleted {n} mentions")
    except ValueError as exc:
        return _with_msg("/settings", f"error: {exc}")
    finally:
        ws.close()


#: path -> action. create_app() binds each as POST.
ACTIONS = {
    "/subscriptions/save": save_subscription,
    "/subscriptions/delete": delete_subscription,
    "/triage": triage,
    "/triage/bulk": bulk_triage,
    "/mutes/add": add_mute,
    "/views/save": save_view,
    "/views/delete": delete_view,
    "/mutes/delete": remove_mute,
    "/alerts/rules/save": save_alert_rule,
    "/alerts/rules/delete": delete_alert_rule,
    "/alerts/check": check_alerts,
    "/alerts/rules/test": test_alert_rule,
    "/annotations/add": add_annotation,
    "/annotations/delete": remove_annotation,
    "/sources/toggle": toggle_source,
    "/sources/collect": collect_now,
    "/live/search": live_search,
    "/sources/schedule": save_schedule,
    "/import": import_csv,
    "/ai/run": run_ai_answers,
    "/briefs/generate": generate_brief,
    "/retention/prune": prune_now,
    "/settings/display": save_display,
    "/users/save": save_user,
    "/users/update": update_user,
    "/tokens/create": create_token,
    "/tokens/revoke": revoke_token,
}

#: Actions that accept a larger body (CSV import), in bytes.
LARGE_BODY = {"/import": 10 * 1024 * 1024}

#: Form fields never copied into the audit log (bulky or free text).
_AUDIT_SKIP = {"csv", "note", "back", "secret", "password"}


def audit_detail(form: dict) -> str:
    """Compact, privacy-aware summary of a form for the audit log."""
    parts = [f"{k}={v[:60]}" for k, v in sorted(form.items()) if k not in _AUDIT_SKIP and v]
    return "; ".join(parts)[:500]
