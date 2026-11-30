"""Graded alerting (G4): the dashboard verdict, routed.

One source of truth: an alert's level IS the Zone 1 verdict of its
scope (watch < elevated < alert) over the last 24h, computed by
web.views.situation. A rule fires when the verdict reaches its minimum
level. Every evaluation is logged with its outcome, so "why didn't I
get paged?" always has an answer:

    delivered     webhook accepted (2xx)
    failed        webhook error (detail says which)
    recorded      no webhook configured - in-app only (Alerts page)
    held_quiet    inside quiet hours / weekend mute
    deduped       same-or-higher level already delivered in the last 12h
    below_level   verdict under the rule's minimum (logged only on demand)

A payload is a digest, not a ping: level, scope, the verdict reasons,
and the top three stories with links - enough to act without opening
the dashboard. Channels:

    json       generic JSON (agent-ready: includes next MCP calls)
    slack      Slack incoming webhook
    feishu     Feishu / Lark custom bot (optional signing secret)
    dingtalk   DingTalk custom robot (optional signing secret)
    wecom      WeCom (企业微信) group robot
    email      SMTP; target is "mailto:a@x.com,b@y.com", server from
               ECHOWATCH_SMTP_* environment variables

Feishu, DingTalk and WeCom answer HTTP 200 even when they reject a
message; their JSON error code is checked, so "delivered" means the
message really landed.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import smtplib
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from . import netguard
from .models import Item
from .web import i18n, views
from .workspace import LEVELS, PAYLOAD_FORMATS, AlertRule, Workspace

DEDUPE_HOURS = 12
LEVEL_WORDS = {"watch": "关注 / Watch", "elevated": "升温 / Elevated", "alert": "告急 / Alert"}


@dataclass
class Outcome:
    rule_id: int
    scope: str
    level: str
    outcome: str
    detail: str = ""

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def scope_items(items: list[Item], ws: Workspace, subscription_id: int | None) -> tuple[list[Item], str]:
    """Items for a rule's scope, mutes applied; plus the scope's display name."""
    kept, _muted = ws.mutes().apply(items)
    if subscription_id is None:
        return kept, "all mentions"
    sub = ws.subscription(subscription_id)
    if sub is None:
        return [], f"deleted subscription #{subscription_id}"
    return [i for i in kept if sub.matches(i)], sub.name


#: Webhook host -> channel, so pasting a bot URL is enough to pick its format.
_HOST_FORMATS = {
    "hooks.slack.com": "slack",
    "open.feishu.cn": "feishu", "open.larksuite.com": "feishu",
    "oapi.dingtalk.com": "dingtalk",
    "qyapi.weixin.qq.com": "wecom",
}
CHANNEL_NAMES = {"json": "Webhook JSON", "slack": "Slack", "feishu": "飞书 Feishu",
                 "dingtalk": "钉钉 DingTalk", "wecom": "企业微信 WeCom", "email": "Email"}


def detect_format(target: str, fallback: str = "json") -> str:
    """Channel for a delivery target: mailto: is email, known bot hosts map to their format."""
    target = target.strip()
    if target.lower().startswith("mailto:"):
        return "email"
    host = (urllib.parse.urlsplit(target).hostname or "").lower()
    return _HOST_FORMATS.get(host, fallback if fallback in PAYLOAD_FORMATS else "json")


def validate_target(target: str, fmt: str) -> None:
    """Raise ValueError when a delivery target cannot work for its channel."""
    if not target:
        return
    if fmt == "email":
        addrs = email_recipients(target)
        if not addrs or not all("@" in a for a in addrs):
            raise ValueError("email target must look like mailto:ops@example.com")
        return
    if urllib.parse.urlsplit(target).scheme not in ("http", "https"):
        raise ValueError("webhook must be an http(s) URL")
    netguard.check_url(target)  # no loopback / LAN / metadata targets (BlockedURL is a ValueError)


def email_recipients(target: str) -> list[str]:
    body = target.strip()[len("mailto:"):] if target.lower().startswith("mailto:") else target
    body = body.split("?", 1)[0]
    return [a.strip() for a in urllib.parse.unquote(body).replace(";", ",").split(",") if a.strip()]


def _digest(scope: str, sit: views.Situation, test: bool) -> tuple[str, list[str], list[dict]]:
    reasons = [i18n.reason_text(k, p, "en") for k, p in sit.reasons]
    stories = [
        {"label": c["label"], "mentions": c["size"], "negative_share": round(c["neg_share"], 3),
         "url": c["first_url"]}
        for c in sit.stories[:3]
    ]
    neg = f"{sit.negative_share:.0%}" if sit.negative_share is not None else "—"
    ratio = f"{sit.volume_ratio:.1f}x" if sit.volume_ratio is not None else "—"
    level = LEVEL_WORDS.get(sit.verdict, sit.verdict)
    headline = (f"[EchoWatch{' TEST' if test else ''}] {level} · {scope} · "
                f"{sit.count} mentions/24h · {ratio} baseline · {neg} negative")
    return headline, reasons, stories


def build_payload(rule: AlertRule, scope: str, sit: views.Situation, base_url: str = "",
                  test: bool = False) -> dict:
    headline, reasons, stories = _digest(scope, sit, test)
    fmt = rule.payload_format
    link = f"{base_url}/alerts" if base_url else ""
    if fmt == "slack":
        lines = [f"*{headline}*"] + [f"• {r}" for r in reasons]
        lines += [f"{n}. <{s['url']}|{s['label']}> ({s['mentions']} mentions)"
                  for n, s in enumerate(stories, 1)]
        if link:
            lines.append(f"<{link}|Open EchoWatch>")
        return {"text": "\n".join(lines)}
    if fmt in ("dingtalk", "wecom", "email"):
        # Markdown: DingTalk and WeCom render it; email sends it as the plain-text body.
        lines = [f"**{headline}**", ""] + [f"- {r}" for r in reasons]
        if stories:
            lines.append("")
        lines += [f"{n}. [{s['label']}]({s['url']}) ({s['mentions']} mentions)"
                  for n, s in enumerate(stories, 1)]
        if link:
            lines += ["", f"[Open EchoWatch]({link})"]
        text = "\n".join(lines)
        if fmt == "dingtalk":
            # "EchoWatch" is in every title, so a keyword-protected robot can allow it.
            return {"msgtype": "markdown", "markdown": {"title": headline[:60], "text": text}}
        if fmt == "wecom":
            return {"msgtype": "markdown", "markdown": {"content": text[:4000]}}
        return {"subject": headline, "text": text}
    if fmt == "feishu":
        lines = [headline] + [f"• {r}" for r in reasons]
        lines += [f"{n}. {s['label']} ({s['mentions']} mentions) {s['url']}"
                  for n, s in enumerate(stories, 1)]
        if link:
            lines.append(f"Open EchoWatch: {link}")
        return {"msg_type": "text", "content": {"text": "\n".join(lines)}}
    return {
        "source": "echowatch", "level": sit.verdict, "scope": scope, "window": "24h", "test": test,
        "mentions": sit.count, "volume_ratio": sit.volume_ratio,
        "negative_share": sit.negative_share, "evidence_quality": sit.confidence,
        "reasons": reasons, "top_stories": stories, "headline": headline,
        "caliber": "sentiment = lexicon baseline estimate",
        # Agent-ready: the exact EchoWatch MCP calls that investigate this
        # alert, so an agent receiving the webhook can act without guessing.
        "next_calls": [
            {"tool": "situation", "args": {"subscription": "" if rule.subscription_id is None else scope,
                                           "window": "24h"}},
            {"tool": "search_mentions", "args": {"keyword": stories[0]["label"][:80] if stories else scope,
                                                 "limit": 20}},
            {"tool": "triage_mention", "args": {"item_key": "<from search results>", "status": "todo"}},
        ],
    }


def _sign(fmt: str, url: str, payload: dict, secret: str, now: float | None = None) -> tuple[str, dict]:
    """Apply Feishu / DingTalk signature rules (both: HMAC-SHA256 over "timestamp\\nsecret")."""
    if not secret:
        return url, payload
    if fmt == "feishu":
        ts = str(int(now or time.time()))
        key = f"{ts}\n{secret}".encode()
        sign = base64.b64encode(hmac.new(key, b"", hashlib.sha256).digest()).decode()
        return url, {**payload, "timestamp": ts, "sign": sign}
    if fmt == "dingtalk":
        ts = str(int((now or time.time()) * 1000))
        mac = hmac.new(secret.encode(), f"{ts}\n{secret}".encode(), hashlib.sha256).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(mac).decode())
        return f"{url}{'&' if '?' in url else '?'}timestamp={ts}&sign={sign}", payload
    return url, payload


def _post(url: str, payload: dict, timeout: float = 10.0) -> tuple[int, str]:
    req = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "EchoWatch-alerts"},
        method="POST",
    )
    with netguard.urlopen(req, timeout=timeout) as resp:  # checked again at send time, every hop
        return resp.status, resp.read(4096).decode("utf-8", errors="replace")


def _vendor_error(body: str) -> str:
    """Feishu / DingTalk / WeCom report rejections in a 200 body; '' when accepted."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError):
        return ""
    if not isinstance(data, dict):
        return ""
    for code_key, msg_key in (("code", "msg"), ("StatusCode", "StatusMessage"), ("errcode", "errmsg")):
        code = data.get(code_key)
        if code not in (None, 0, "0"):
            return f"{code_key} {code}: {data.get(msg_key, '')}"[:200]
    return ""


def smtp_configured() -> bool:
    return bool(os.environ.get("ECHOWATCH_SMTP_HOST"))


def _send_email(target: str, payload: dict) -> str:
    host = os.environ.get("ECHOWATCH_SMTP_HOST", "")
    if not host:
        raise RuntimeError("set ECHOWATCH_SMTP_HOST (and _PORT/_USER/_PASSWORD/_FROM) to send email")
    mode = os.environ.get("ECHOWATCH_SMTP_TLS", "starttls").lower()
    port = int(os.environ.get("ECHOWATCH_SMTP_PORT") or (465 if mode == "ssl" else 587))
    user = os.environ.get("ECHOWATCH_SMTP_USER", "")
    msg = EmailMessage()
    msg["Subject"] = payload["subject"]
    msg["From"] = os.environ.get("ECHOWATCH_SMTP_FROM") or user or "echowatch@localhost"
    msg["To"] = ", ".join(email_recipients(target))
    msg.set_content(payload["text"])
    smtp_cls = smtplib.SMTP_SSL if mode == "ssl" else smtplib.SMTP
    with smtp_cls(host, port, timeout=15) as smtp:
        if mode == "starttls":
            smtp.starttls()
        if user:
            smtp.login(user, os.environ.get("ECHOWATCH_SMTP_PASSWORD", ""))
        refused = smtp.send_message(msg)
    if refused:
        raise RuntimeError(f"refused: {', '.join(refused)}")
    return f"sent to {len(email_recipients(target))} recipient(s)"


def dispatch(rule: AlertRule, payload: dict, post=_post, send_email=_send_email) -> tuple[bool, str]:
    """Send one payload over the rule's channel. Never raises: (ok, detail)."""
    try:
        if rule.payload_format == "email":
            return True, send_email(rule.webhook_url, payload)
        url, body = _sign(rule.payload_format, rule.webhook_url, payload, rule.secret)
        result = post(url, body)
        status, text = result if isinstance(result, tuple) else (result, "")
        if not 200 <= int(status) < 300:
            return False, f"HTTP {status}"
        err = _vendor_error(text) if rule.payload_format in ("feishu", "dingtalk", "wecom") else ""
        return (False, f"HTTP {status}, {err}") if err else (True, f"HTTP {status}")
    except Exception as exc:  # noqa: BLE001 - a failed delivery is an outcome, not a crash
        return False, f"{type(exc).__name__}: {exc}"[:300]


def send_test(items: list[Item], ws: Workspace, rule_id: int, now: datetime | None = None,
              base_url: str = "", post=_post, send_email=_send_email) -> Outcome:
    """Send the rule's current digest, marked TEST, ignoring level, dedupe and quiet hours."""
    now = now or datetime.now(timezone.utc)
    rule = ws.alert_rule(rule_id)
    if rule is None:
        raise ValueError(f"no alert rule #{rule_id}")
    if not rule.webhook_url:
        raise ValueError("this rule has no channel - it records in-app only")
    rid: int = int(rule.id or 0)  # a stored rule always has an id
    scoped, scope = scope_items(items, ws, rule.subscription_id)
    sit = views.situation(scoped, window="24h", now=now)
    ok, detail = dispatch(rule, build_payload(rule, scope, sit, base_url, test=True), post, send_email)
    outcome = Outcome(rid, scope, sit.verdict, "test_ok" if ok else "test_failed", detail)
    ws.log_alert(rid, rule.subscription_id, scope, sit.verdict, outcome.outcome, detail, now)
    return outcome


#: Verdicts ordered for "worst of the day" (na: too little data to judge).
_RANK = {"na": -1, "calm": 0, **{lv: n + 1 for n, lv in enumerate(LEVELS)}}


def backtest(items: list[Item], ws: Workspace, rule: AlertRule, days: int = 30, step_hours: int = 1,
             now: datetime | None = None) -> dict:
    """Replay one rule over the past: what would it have sent, and when?

    Checks the 24h verdict every `step_hours` (the scheduler's default
    rhythm) with the same level threshold, DEDUPE_HOURS merge and quiet
    hours as evaluate(). Nothing is sent and nothing is logged. Each
    check only sees mentions published before it, so the replay never
    uses hindsight. Returns the would-send events plus a per-day summary.
    """
    now = (now or datetime.now(timezone.utc)).replace(minute=0, second=0, microsecond=0)
    scoped, scope = scope_items(items, ws, rule.subscription_id)
    floor = LEVELS.index(rule.min_level) if rule.min_level in LEVELS else 0
    fires: list[dict] = []
    held = deduped = checks = 0
    last: tuple[datetime, str] | None = None
    day_max: dict[str, str] = {}
    t = now - timedelta(days=days)
    while t <= now:
        checks += 1
        sit = views.situation(scoped, window="24h", now=t, with_stories=False)
        level = sit.verdict
        day = t.date().isoformat()
        if _RANK.get(level, -1) > _RANK.get(day_max.get(day, ""), -2):
            day_max[day] = level
        if level in LEVELS and LEVELS.index(level) >= floor:
            if last and t - last[0] < timedelta(hours=DEDUPE_HOURS) and LEVELS.index(last[1]) >= LEVELS.index(level):
                deduped += 1
            elif rule.in_quiet(t):
                held += 1
            else:
                fires.append({"at": t, "level": level, "reasons": sit.reasons, "count": sit.count})
                last = (t, level)
        t += timedelta(hours=step_hours)
    by_level = {lv: sum(1 for f in fires if f["level"] == lv) for lv in LEVELS}
    return {"scope": scope, "days": days, "checks": checks, "fires": fires, "by_level": by_level,
            "deduped": deduped, "held": held,
            "day_levels": [{"day": d, "level": lv} for d, lv in sorted(day_max.items())]}


def current_levels(items: list[Item], ws: Workspace, now: datetime | None = None) -> list[dict]:
    """Watch board: the 24h verdict for 'all mentions' and every subscription."""
    now = now or datetime.now(timezone.utc)
    rows = []
    scopes: list[int | None] = [None, *(s.id for s in ws.subscriptions())]
    for sid in scopes:
        scoped, name = scope_items(items, ws, sid)
        sit = views.situation(scoped, window="24h", now=now, with_stories=False)  # board: no stories
        rows.append({"subscription_id": sid, "scope": name, "situation": sit})
    return rows


def evaluate(items: list[Item], ws: Workspace, now: datetime | None = None,
             deliver: bool = True, base_url: str = "", post=_post,
             send_email=_send_email) -> list[Outcome]:
    """Run every enabled rule once; log and return each outcome."""
    now = now or datetime.now(timezone.utc)
    out: list[Outcome] = []
    for rule in ws.alert_rules():
        if not rule.enabled:
            continue
        rid: int = int(rule.id or 0)  # a stored rule always has an id
        scoped, scope = scope_items(items, ws, rule.subscription_id)
        sit = views.situation(scoped, window="24h", now=now, with_stories=False)
        level = sit.verdict
        if level not in LEVELS or LEVELS.index(level) < LEVELS.index(rule.min_level):
            out.append(Outcome(rid, scope, level, "below_level"))
            continue  # not logged: the board already shows the level
        last = ws.last_delivered(rid)
        if last is not None:
            age = now - datetime.fromisoformat(last["fired_at"])
            if age < timedelta(hours=DEDUPE_HOURS) and LEVELS.index(last["level"]) >= LEVELS.index(level):
                outcome = Outcome(rid, scope, level, "deduped",
                                  f"{last['level']} delivered {age.total_seconds() / 3600:.1f}h ago")
                ws.log_alert(rid, rule.subscription_id, scope, level, outcome.outcome, outcome.detail, now)
                out.append(outcome)
                continue
        if rule.in_quiet(now):
            outcome = Outcome(rid, scope, level, "held_quiet", "quiet hours / weekend mute")
        elif not rule.webhook_url:
            outcome = Outcome(rid, scope, level, "recorded", "no channel - in-app only")
        elif not deliver:
            outcome = Outcome(rid, scope, level, "recorded", "dry run")
        else:
            sit = views.situation(scoped, window="24h", now=now)  # stories only for a real send
            ok, detail = dispatch(rule, build_payload(rule, scope, sit, base_url), post, send_email)
            outcome = Outcome(rid, scope, level, "delivered" if ok else "failed", detail)
        ws.log_alert(rid, rule.subscription_id, scope, level, outcome.outcome, outcome.detail, now)
        out.append(outcome)
    return out
