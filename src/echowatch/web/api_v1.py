"""REST API v1: the dashboard's data and actions, for scripts and integrations.

Every endpoint reads and writes through the same layers as the dashboard
pages (pages._load, views.situation, Workspace), so numbers, calibers and
filters are identical everywhere. Authentication and roles are enforced by
the web middleware (web.auth): send `Authorization: Bearer ew_...`; GET
needs viewer, writes need editor, /users needs admin.

Conventions:
    - JSON in, JSON out; times are ISO-8601 UTC.
    - Lists: {"data": [...], "page": n, "per_page": n, "total": n}.
    - Errors: {"error": {"code": "...", "message": "..."}} with a 4xx status.
    - Mentions are addressed by item key "<source>:<external_id>".

The route table below is the single source for the handlers, the OpenAPI
document (/api/v1/openapi.json) and the reference page (/api/docs).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import unquote, urlsplit

from .. import __version__, alerting
from ..store import Store
from ..workspace import LEVELS, TRIAGE_STATUSES, AlertRule, Subscription, Workspace, item_key, split_terms
from . import pages, views

MAX_PER_PAGE = 200


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _int(value, name: str, default: int | None = None, lo: int = 1, hi: int = 10**9) -> int | None:
    if value in (None, ""):
        return default
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ApiError(400, "bad_request", f"{name} must be an integer") from None
    if not lo <= n <= hi:
        raise ApiError(400, "bad_request", f"{name} must be between {lo} and {hi}")
    return n


def _sub_id(ws: Workspace, value: str) -> int | None:
    """Subscription by id or exact name; empty = all mentions."""
    if not value:
        return None
    if value.isdigit():
        if ws.subscription(int(value)) is None:
            raise ApiError(404, "not_found", f"no subscription #{value}")
        return int(value)
    for sub in ws.subscriptions():
        if sub.name.lower() == value.lower():
            return sub.id
    raise ApiError(404, "not_found", f"no subscription named {value!r}")


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()


def mask_destination(target: str) -> str:
    """A delivery target with its credential part removed.

    Slack, Feishu, DingTalk and WeCom webhook URLs *are* the credential (whoever
    has the URL can post), so anyone below admin sees only the host:
    https://hooks.slack.com/… ; mailto targets show the domain only.
    """
    target = (target or "").strip()
    if not target:
        return ""
    if target.lower().startswith("mailto:"):
        domains = sorted({a.split("@", 1)[1] for a in alerting.email_recipients(target) if "@" in a})
        return "mailto:…@" + ", ".join(domains) if domains else "mailto:…"
    parts = urlsplit(target)
    return f"{parts.scheme}://{parts.hostname or ''}/…"


def _rule_dict(rule: AlertRule, full: bool = False) -> dict:
    return {"id": rule.id, "subscription_id": rule.subscription_id, "min_level": rule.min_level,
            "destination": rule.webhook_url if full else mask_destination(rule.webhook_url),
            "channel": rule.payload_format, "signed": bool(rule.secret),
            "quiet_start": rule.quiet_start, "quiet_end": rule.quiet_end, "weekend_mute": rule.weekend_mute,
            "tz_offset_hours": rule.tz_offset_hours, "enabled": rule.enabled}


def _sit_dict(sit) -> dict:
    return {"verdict": sit.verdict, "window": sit.window, "mentions": sit.count,
            "volume_ratio": sit.volume_ratio, "negative_share": sit.negative_share,
            "evidence_quality": sit.confidence}


# ---- handlers: (db_path, query: dict, body: dict, path_args: dict, identity) -> (status, payload)

def me(db, q, body, args, ident):
    user = ident.user
    return 200, {"via": ident.via, "role": ident.role,
                 "user": user.to_dict() if user is not None and user.id else None,
                 "token": ident.token.to_dict() if ident.token is not None else None,
                 "version": __version__, "caliber": views.CALIBER_VERSION}


def situation(db, q, body, args, ident):
    window = q.get("window", views.DEFAULT_WINDOW)
    if window not in views.WINDOWS:
        raise ApiError(400, "bad_request", f"window must be one of {', '.join(views.WINDOWS)}")
    ws = Workspace(db)
    try:
        sid = _sub_id(ws, q.get("subscription", ""))
    finally:
        ws.close()
    ctx = pages.overview_page(db, window=window, sub=str(sid or ""))
    sit = ctx["sit"]
    return 200, {
        "scope": {"subscription_id": sid, "name": sit.keyword or "all mentions"},
        **_sit_dict(sit),
        "reasons": [{"key": k, "text": text} for k, text in ctx["reasons"]],
        "distance_to_next": ctx["distance"],
        "receipt": ctx["receipt"],
        "top_stories": [{"label": c["label"], "mentions": c["size"], "negative_share": round(c["neg_share"], 3),
                         "url": c["first_url"]} for c in sit.stories[:5]],
    }


def mentions(db, q, body, args, ident):
    window, pol, status = pages._norm_mention_params(q.get("window", "30d"), q.get("sentiment", ""),
                                                     q.get("status", ""))
    page = _int(q.get("page"), "page", 1)
    per_page = _int(q.get("per_page"), "per_page", 50, hi=MAX_PER_PAGE)
    data = pages._load(db)
    try:
        sid = _sub_id(data.ws, q.get("subscription", ""))
        f = pages._filtered_mentions(data, db, q.get("q", ""), q.get("source", ""), pol, window, sid, status)
        rows = f["scored"][(page - 1) * per_page: page * per_page]
        out = []
        for s in rows:
            it, key = s.item, item_key(s.item)
            tri = f["triage"].get(key, {})
            out.append({"key": key, "source": it.source, "author": it.author, "title": views.display_title(it, 500),
                        "url": it.url, "published_at": _iso(it.published_at),
                        "sentiment": {"score": round(s.score, 4), "polarity": s.polarity, "caliber": "lexicon-estimate"},
                        "triage": {"status": tri.get("status", "new"), "tags": tri.get("tags", []),
                                   "note": tri.get("note", "")}})
        return 200, {"data": out, "page": page, "per_page": per_page, "total": len(f["scored"])}
    finally:
        data.ws.close()


def triage(db, q, body, args, ident):
    key = unquote(args["key"])
    if ":" not in key:
        raise ApiError(400, "bad_request", "mention key is '<source>:<external_id>'")
    status = body.get("status")
    if status is not None and status not in ("new", *TRIAGE_STATUSES):
        raise ApiError(400, "bad_request", f"status must be one of new, {', '.join(TRIAGE_STATUSES)}")
    tags = body.get("tags")
    if tags is not None and not (isinstance(tags, list) and all(isinstance(t, str) for t in tags)):
        raise ApiError(400, "bad_request", "tags must be a list of strings")
    ws = Workspace(db)
    try:
        result = ws.set_triage(key, status=status, tags=tags, note=body.get("note"))
        ws.audit(ident.actor, "api.triage", f"{key} status={status}")
        return 200, result
    finally:
        ws.close()


def list_subscriptions(db, q, body, args, ident):
    ws = Workspace(db)
    try:
        subs = [s.to_dict() for s in ws.subscriptions()]
    finally:
        ws.close()
    return 200, {"data": subs, "page": 1, "per_page": len(subs), "total": len(subs)}


def _sub_from_body(body: dict, sub_id: int | None) -> Subscription:
    def terms(name):
        value = body.get(name, [])
        return split_terms(value) if isinstance(value, str) else [str(v).strip() for v in value if str(v).strip()]
    return Subscription(id=sub_id, name=str(body.get("name", "")).strip(), any_terms=terms("any_terms"),
                        all_terms=terms("all_terms"), exclude_terms=terms("exclude_terms"), sources=terms("sources"))


def save_subscription(db, q, body, args, ident):
    sub_id = _int(args.get("id"), "id") if args.get("id") else None
    ws = Workspace(db)
    try:
        if sub_id is not None and ws.subscription(sub_id) is None:
            raise ApiError(404, "not_found", f"no subscription #{sub_id}")
        try:
            sub = ws.save_subscription(_sub_from_body(body, sub_id))
        except ValueError as exc:
            raise ApiError(400, "bad_request", str(exc)) from None
        except sqlite3.IntegrityError:
            raise ApiError(409, "conflict", "a subscription with this name already exists") from None
        ws.audit(ident.actor, "api.subscriptions.save", f"#{sub.id} {sub.name}")
        return (201 if sub_id is None else 200), sub.to_dict()
    finally:
        ws.close()


def delete_subscription(db, q, body, args, ident):
    sub_id = _int(args["id"], "id")
    ws = Workspace(db)
    try:
        if ws.subscription(sub_id) is None:
            raise ApiError(404, "not_found", f"no subscription #{sub_id}")
        ws.delete_subscription(sub_id)
        ws.audit(ident.actor, "api.subscriptions.delete", f"#{sub_id}")
        return 200, {"deleted": sub_id}
    finally:
        ws.close()


def alert_levels(db, q, body, args, ident):
    data = pages._load(db)
    try:
        board = alerting.current_levels(data.all_items, data.ws)
    finally:
        data.ws.close()
    rows = [{"subscription_id": b["subscription_id"], "scope": b["scope"], **_sit_dict(b["situation"])} for b in board]
    return 200, {"data": rows, "page": 1, "per_page": len(rows), "total": len(rows)}


def list_rules(db, q, body, args, ident):
    ws = Workspace(db)
    try:
        rules = [_rule_dict(r, full=ident.role == "admin") for r in ws.alert_rules()]
    finally:
        ws.close()
    return 200, {"data": rules, "page": 1, "per_page": len(rules), "total": len(rules)}


def create_rule(db, q, body, args, ident):
    dest = str(body.get("destination", "")).strip()
    channel = body.get("channel") or alerting.detect_format(dest)
    try:
        alerting.validate_target(dest, channel)
        rule = AlertRule(
            id=None, subscription_id=body.get("subscription_id"), min_level=body.get("min_level", "elevated"),
            webhook_url=dest, payload_format=channel, secret=str(body.get("secret", "")),
            quiet_start=body.get("quiet_start"), quiet_end=body.get("quiet_end"),
            weekend_mute=bool(body.get("weekend_mute", False)), tz_offset_hours=float(body.get("tz_offset_hours", 0)),
        )
        if rule.min_level not in LEVELS:
            raise ValueError(f"min_level must be one of {', '.join(LEVELS)}")
        ws = Workspace(db)
        try:
            if rule.subscription_id is not None and ws.subscription(int(rule.subscription_id)) is None:
                raise ApiError(404, "not_found", f"no subscription #{rule.subscription_id}")
            ws.save_alert_rule(rule)
            ws.audit(ident.actor, "api.alerts.rules.create", f"#{rule.id} channel={rule.payload_format}")
        finally:
            ws.close()
    except (ValueError, TypeError) as exc:
        raise ApiError(400, "bad_request", str(exc)) from None
    return 201, _rule_dict(rule, full=ident.role == "admin")


def delete_rule(db, q, body, args, ident):
    rid = _int(args["id"], "id")
    ws = Workspace(db)
    try:
        if ws.alert_rule(rid) is None:
            raise ApiError(404, "not_found", f"no alert rule #{rid}")
        ws.delete_alert_rule(rid)
        ws.audit(ident.actor, "api.alerts.rules.delete", f"#{rid}")
        return 200, {"deleted": rid}
    finally:
        ws.close()


def test_rule(db, q, body, args, ident, post=None, send_email=None):
    rid = _int(args["id"], "id")
    store = Store(db)
    try:
        items = store.fetch_all()
    finally:
        store.close()
    ws = Workspace(db)
    try:
        kwargs = {k: v for k, v in (("post", post), ("send_email", send_email)) if v}
        try:
            out = alerting.send_test(items, ws, rid, **kwargs)
        except ValueError as exc:
            raise ApiError(404 if "no alert rule" in str(exc) else 400, "bad_request", str(exc)) from None
        ws.audit(ident.actor, "api.alerts.rules.test", f"#{rid} {out.outcome}")
        return 200, out.to_dict()
    finally:
        ws.close()


def alert_log(db, q, body, args, ident):
    limit = _int(q.get("limit"), "limit", 50, hi=500)
    ws = Workspace(db)
    try:
        rows = ws.alert_log(limit)
    finally:
        ws.close()
    return 200, {"data": rows, "page": 1, "per_page": limit, "total": len(rows)}


def sources(db, q, body, args, ident):
    data = pages._load(db)
    try:
        health = views.source_health(data.stats, {}, datetime.now(timezone.utc))
    finally:
        data.ws.close()
    return 200, {"data": health, "page": 1, "per_page": len(health), "total": len(health)}


def list_users(db, q, body, args, ident):
    ws = Workspace(db)
    try:
        users = [u.to_dict() for u in ws.accounts().users()]
    finally:
        ws.close()
    return 200, {"data": users, "page": 1, "per_page": len(users), "total": len(users)}


def audit_log(db, q, body, args, ident):
    limit = _int(q.get("limit"), "limit", 100, hi=1000)
    ws = Workspace(db)
    try:
        rows = ws.audit_log(limit)
    finally:
        ws.close()
    return 200, {"data": rows, "page": 1, "per_page": limit, "total": len(rows)}


# ---- route table (handlers + OpenAPI from one place) ------------------------

@dataclass
class Route:
    method: str
    path: str
    handler: Callable[..., tuple[int, dict]]
    summary: str
    role: str
    tag: str
    query: list[tuple[str, str]] = field(default_factory=list)  # (name, description)
    body: str = ""  # one-line description of the JSON body, when there is one


WINDOW_Q = ("window", "24h | 7d | 30d")
SUB_Q = ("subscription", "subscription id or exact name; empty = all mentions")

ROUTES = [
    Route("GET", "/api/v1/me", me, "Who the token or session belongs to, its role and the API version",
          "viewer", "Account"),
    Route("GET", "/api/v1/situation", situation,
          "Verdict, reasons, distance to the next level, top stories and the verifiable receipt for a scope",
          "viewer", "Situation", [SUB_Q, ("window", "24h | 7d (default) | 30d")]),
    Route("GET", "/api/v1/mentions", mentions, "Mentions with sentiment and triage state, newest scope first",
          "viewer", "Mentions",
          [("q", "full-text search"), SUB_Q, ("source", "source name, e.g. hn"),
           ("sentiment", "pos | neu | neg"), ("status", "new | todo | done | ignored | all (default: inbox)"),
           ("window", "24h | 7d | 30d (default)"), ("page", "1-based"), ("per_page", f"1-{MAX_PER_PAGE}, default 50")]),
    Route("PATCH", "/api/v1/mentions/{key}", triage, "Set a mention's triage status, tags and/or note",
          "editor", "Mentions", body='{"status": "todo|done|ignored|new", "tags": ["..."], "note": "..."}'),
    Route("GET", "/api/v1/subscriptions", list_subscriptions, "All subscriptions (structured queries)",
          "viewer", "Subscriptions"),
    Route("POST", "/api/v1/subscriptions", save_subscription, "Create a subscription", "editor", "Subscriptions",
          body='{"name": "Acme", "any_terms": ["Acme"], "all_terms": [], "exclude_terms": [], "sources": []}'),
    Route("PUT", "/api/v1/subscriptions/{id}", save_subscription, "Replace a subscription", "editor",
          "Subscriptions", body="same as POST"),
    Route("DELETE", "/api/v1/subscriptions/{id}", delete_subscription,
          "Delete a subscription (and its alert rules)", "editor", "Subscriptions"),
    Route("GET", "/api/v1/alerts/levels", alert_levels, "The watch board: 24h level of every scope",
          "viewer", "Alerts"),
    Route("GET", "/api/v1/alerts/rules", list_rules,
          "Alert rules (signing secrets are never returned; destinations are masked to the host below admin)",
          "viewer", "Alerts"),
    Route("POST", "/api/v1/alerts/rules", create_rule, "Create an alert rule; channel detected from the destination",
          "editor", "Alerts",
          body='{"subscription_id": 1, "min_level": "elevated", "destination": "https://open.feishu.cn/...", '
               '"channel": "auto|json|slack|feishu|dingtalk|wecom|email", "secret": "", "quiet_start": 22, '
               '"quiet_end": 7, "tz_offset_hours": 8, "weekend_mute": false}'),
    Route("DELETE", "/api/v1/alerts/rules/{id}", delete_rule, "Delete an alert rule", "editor", "Alerts"),
    Route("POST", "/api/v1/alerts/rules/{id}/test", test_rule, "Send a marked test digest over the rule's channel now",
          "editor", "Alerts"),
    Route("GET", "/api/v1/alerts/log", alert_log, "Every evaluation and delivery outcome, newest first",
          "viewer", "Alerts", [("limit", "1-500, default 50")]),
    Route("GET", "/api/v1/sources", sources, "Per-source freshness and totals", "viewer", "Sources"),
    Route("GET", "/api/v1/audit", audit_log, "Who changed what, newest first", "admin", "Account",
          [("limit", "1-1000, default 100")]),
    Route("GET", "/api/v1/users", list_users, "People and roles", "admin", "Account"),
]


def _match_path(pattern: str, path: str) -> dict | None:
    want, got = pattern.strip("/").split("/"), path.strip("/").split("/")
    if len(want) != len(got):
        return None
    args = {}
    for w, g in zip(want, got, strict=True):
        if w.startswith("{") and w.endswith("}"):
            if not g:
                return None
            args[w[1:-1]] = g
        elif w != g:
            return None
    return args


def dispatch(db: str, method: str, path: str, query: dict, raw_body: bytes, identity) -> tuple[int, dict]:
    """Route one API request; always returns (status, JSON-able payload)."""
    def error(status: int, code: str, message: str) -> tuple[int, dict]:
        return status, {"error": {"code": code, "message": message}}

    allowed = set()
    for route in ROUTES:
        args = _match_path(route.path, path)
        if args is None:
            continue
        if route.method != method:
            allowed.add(route.method)
            continue
        try:
            body = json.loads(raw_body.decode("utf-8")) if raw_body.strip() else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            return error(400, "bad_request", "body is not valid JSON")
        if not isinstance(body, dict):
            return error(400, "bad_request", "the JSON body must be an object")
        try:
            return route.handler(db, query, body, args, identity)
        except ApiError as exc:
            return error(exc.status, exc.code, exc.message)
    if allowed:
        return error(405, "method_not_allowed", f"use {', '.join(sorted(allowed))}")
    return error(404, "not_found", f"no API route {method} {path}")


def openapi() -> dict:
    """OpenAPI 3.1 document generated from ROUTES."""
    paths: dict = {}
    for r in ROUTES:
        op = {
            "summary": r.summary, "tags": [r.tag],
            "description": f"Requires role: {r.role}.",
            "parameters": [{"name": n, "in": "query", "required": False, "description": d, "schema": {"type": "string"}}
                           for n, d in r.query]
                          + [{"name": seg[1:-1], "in": "path", "required": True, "schema": {"type": "string"}}
                             for seg in r.path.split("/") if seg.startswith("{")],
            "responses": {"200": {"description": "OK"}, "401": {"$ref": "#/components/responses/Error"},
                          "403": {"$ref": "#/components/responses/Error"}},
        }
        if r.body:
            op["requestBody"] = {"required": True, "content": {"application/json": {
                "schema": {"type": "object"}, "example": r.body}}}
        paths.setdefault(r.path, {})[r.method.lower()] = op
    return {
        "openapi": "3.1.0",
        "info": {"title": "EchoWatch API", "version": "v1",
                 "description": "Listening data and actions. Authenticate with a personal API token: "
                                "Authorization: Bearer ew_... (create one under Settings > API tokens)."},
        "servers": [{"url": "/"}],
        "security": [{"bearer": []}],
        "components": {
            "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}},
            "responses": {"Error": {"description": "Error", "content": {"application/json": {"schema": {
                "type": "object", "properties": {"error": {"type": "object", "properties": {
                    "code": {"type": "string"}, "message": {"type": "string"}}}}}}}}},
        },
        "paths": paths,
    }
