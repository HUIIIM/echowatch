"""HTML page context builders.

Each builder is a plain function: (db_path, **query params) -> dict.
No framework, no request object - tests call them directly, and
app.create_app() only renders the dict through Jinja2. Query params
arrive as strings from the URL; every builder validates its own and
falls back to a safe default instead of raising.

Every page shares one loading path (_Loaded): stored mentions with the
operator's mutes applied, so a muted author or term disappears from
every count, chart, story, alert and export at once - never from just
one view.
"""

from __future__ import annotations

import hashlib
import html
import os
import re
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .. import __version__, ai_answers, alerting, charts, search
from ..analysis import llm as llm_layer
from ..config import DEFAULT_DB_PATH
from ..models import Item
from ..report import weekly
from ..store import Store
from ..workspace import LEVELS, TRIAGE_STATUSES, Subscription, Workspace, item_key
from . import app as api
from . import i18n, views

#: Main navigation in workflow order: judge -> read -> drill -> compare ->
#: act -> configure -> deliver.
NAV = [
    ("/", "态势"), ("/mentions", "提及"), ("/events", "事件"), ("/compare", "对比"),
    ("/ai", "AI 答案"), ("/alerts", "预警"), ("/subscriptions", "订阅"), ("/sources", "数据源"),
    ("/briefs", "简报"), ("/settings", "设置"),
]
VERDICT_WORDS = {"na": "数据不足", "calm": "平稳", "watch": "关注", "elevated": "升温", "alert": "告急"}
STATUS_WORDS = {"ok": "新鲜", "wip": "偏旧", "plan": "停滞"}
POL_WORDS = {"pos": "正面", "neu": "中性", "neg": "负面"}
TRIAGE_WORDS = {"new": "未处理", "todo": "待处理", "done": "已处理", "ignored": "已忽略"}
ROLE_WORDS = {"viewer": "只读", "editor": "编辑", "admin": "管理员"}
OUTCOME_WORDS = {"delivered": "已送达", "failed": "送达失败", "recorded": "仅站内",
                 "held_quiet": "免打扰中", "deduped": "已合并", "below_level": "未达级别",
                 "test_ok": "测试已送达", "test_failed": "测试失败"}
QUALITY_ZH = {
    "q_sample": "样本量（≥50 条满分）",
    "q_spread": "来源分布（≥3 个来源满分）",
    "q_baseline": "可比基线（有历史来源的提及占比）",
    "q_backend": "情感通道（词典基线）",
    "q_fresh": "新鲜度（最新提及 ≤6 小时满分）",
}
PROMPT_WORDS = {"overview": "它是什么", "risks": "批评与风险", "alternatives": "推荐替代品"}
#: Display time zones offered in Settings (IANA names; storage stays UTC).
TZ_CHOICES = [
    ("UTC", "UTC"), ("Asia/Shanghai", "北京 / 上海 UTC+8"), ("Asia/Hong_Kong", "香港 UTC+8"),
    ("Asia/Taipei", "台北 UTC+8"), ("Asia/Singapore", "新加坡 UTC+8"), ("Asia/Tokyo", "东京 UTC+9"),
    ("Europe/London", "London"), ("Europe/Berlin", "Berlin / Paris"),
    ("America/New_York", "New York"), ("America/Los_Angeles", "Los Angeles"),
]
MENTIONS_PAGE_SIZE = 100


# --------------------------------------------------------------------
# shared plumbing
# --------------------------------------------------------------------

def _url_for(lang: str):
    def url(path: str, **params) -> str:
        q = {k: v for k, v in params.items() if v not in (None, "")}
        if lang == "en":
            q["lang"] = "en"
        return path + ("?" + urlencode(q) if q else "")
    return url


def _ago(lang: str):
    t = i18n.translator(lang)
    sep = "" if lang == "en" else " "

    def ago(hours: float | None) -> str:
        if hours is None:
            return "—"
        if hours < 1:
            return t("刚刚")
        if hours < 48:
            return f"{hours:.0f}{sep}{t('小时前')}"
        return f"{hours / 24:.0f}{sep}{t('天前')}"
    return ago


def _int(value, default: int | None = None) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def demo_mode() -> bool:
    """ECHOWATCH_DEMO=1: public read-only showcase (no writes, authors pseudonymized).
    The sandbox is a demo too: same pseudonyms, banner and closed exports."""
    return _flag("ECHOWATCH_DEMO") or sandbox_mode()


def sandbox_mode() -> bool:
    """ECHOWATCH_SANDBOX=1: public hands-on demo - visitors may change their own
    copy of the snapshot; anything that reaches outside it stays closed."""
    return _flag("ECHOWATCH_SANDBOX")


def pseudonym(author: str) -> str:
    """Stable, non-reversible stand-in for a real author name on the public demo."""
    if not author:
        return ""
    salt = os.environ.get("ECHOWATCH_SESSION_SECRET", "echowatch-demo")
    return "user-" + hashlib.sha256(f"{salt}:{author.lower()}".encode()).hexdigest()[:6]


def display_tz_name(ws: Workspace | None = None) -> str:
    """Settings page choice, else ECHOWATCH_TZ, else UTC."""
    name = ws.get_setting("display_tz") if ws is not None else ""
    return name or os.environ.get("ECHOWATCH_TZ", "") or "UTC"


def resolve_tz(name: str) -> tzinfo:
    """IANA name -> tzinfo; unknown names fall back to UTC rather than failing a page."""
    if not name or name.upper() == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def tz_label(tz: tzinfo, at: datetime | None = None) -> str:
    """'UTC', 'UTC+8', 'UTC-4:30' - short and unambiguous next to a time."""
    off = (at or datetime.now(timezone.utc)).astimezone(tz).utcoffset() or timedelta(0)
    minutes = int(off.total_seconds() // 60)
    if minutes == 0:
        return "UTC"
    sign, minutes = ("+" if minutes > 0 else "-"), abs(minutes)
    return f"UTC{sign}{minutes // 60}" + (f":{minutes % 60:02d}" if minutes % 60 else "")


def _when(tz: tzinfo):
    """Template helper: a stored UTC instant (datetime or ISO text) in the display zone."""
    def when(value) -> str:
        if not value:
            return "—"
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                return value[:16]
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(tz).strftime("%Y-%m-%d %H:%M")
    return when


def shell(page: str, lang: str, request_params: dict, tz: tzinfo | None = None) -> dict:
    """Context every template needs (nav, language, helpers, labels)."""
    tz = tz or resolve_tz(display_tz_name())
    now = datetime.now(timezone.utc)
    lang = i18n.norm_lang(lang)
    params = {k: v for k, v in request_params.items() if k != "lang" and v not in (None, "")}
    if lang == "zh":
        params["lang"] = "en"
    return {
        "lang": lang,
        "t": i18n.translator(lang),
        "url": _url_for(lang),
        "ago": _ago(lang),
        "lang_url": page + ("?" + urlencode(params) if params else ""),
        "nav": NAV,
        "current": page,
        "stamp": f"{now.astimezone(tz):%Y-%m-%d %H:%M} {tz_label(tz, now)}",
        "when": _when(tz),
        "tz_label": tz_label(tz, now),
        "demo": demo_mode(),
        "sandbox": sandbox_mode(),
        "version": f"v{__version__}",
        "q": request_params.get("q", ""),
        "windows": list(views.WINDOWS),
        "status_words": STATUS_WORDS,
        "pol_words": POL_WORDS,
        "verdict_words": VERDICT_WORDS,
        "role_words": ROLE_WORDS,
        "triage_words": TRIAGE_WORDS,
        "colon": ": " if lang == "en" else "：",
        "flash": i18n.flash_text(request_params.get("msg", ""), lang),
        "flash_error": request_params.get("msg", "").startswith("error"),
    }


@dataclass
class _Loaded:
    items: list[Item]  # mutes applied
    all_items: list[Item]  # raw store, for totals that must not hide anything
    muted: int
    stats: list[dict]
    subs: list[Subscription]
    ws: Workspace
    tz: tzinfo = timezone.utc

    def scope(self, sub_id: int | None) -> tuple[list[Item], Subscription | None]:
        sub = next((s for s in self.subs if s.id == sub_id), None) if sub_id else None
        if sub is None:
            return self.items, None
        return [i for i in self.items if sub.matches(i)], sub


def _load(db_path: str) -> _Loaded:
    store = Store(db_path)
    try:
        items, stats = store.fetch_all(), store.source_stats()
    finally:
        store.close()
    ws = Workspace(db_path)
    kept, muted = ws.mutes().apply(items)
    if demo_mode():
        items = [demo_item(i) for i in items]
        kept = [demo_item(i) for i in kept]
    return _Loaded(kept, items, muted, stats, ws.subscriptions(), ws, resolve_tz(display_tz_name(ws)))


def demo_item(item: Item) -> Item:
    """The public-demo view of a mention: pseudonymous author, and no link
    when the link itself names the author (bsky.app/profile/<handle>/…,
    Mastodon's /@user/…): a pseudonym next to the real handle is no pseudonym."""
    handle = (item.author or "").strip().lower().lstrip("@")
    url = item.url
    if len(handle) >= 3 and handle in (url or "").lower():  # short names would match unrelated URLs
        url = ""
    return replace(item, author=pseudonym(item.author), url=url)


_FORMULA_LEAD = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(value: object) -> str:
    """Spreadsheet-safe cell text: a leading = + - @ (or tab/CR) is prefixed with
    an apostrophe so Excel/Sheets show it as text instead of running a formula
    (collected text is third-party content)."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA_LEAD) else text


def mark(text: str, terms: list[str]) -> str:
    """HTML-escape, then wrap query terms in <mark> (site DNA: yellow highlight).

    Returns safe HTML; templates render it with |safe.
    """
    out = html.escape(text)
    alts = sorted({html.escape(x) for x in terms if x.strip()}, key=len, reverse=True)
    if not alts:
        return out
    # one alternation pass, longest first: "agents" wins over "agent", no nesting
    return re.sub("(?i)(" + "|".join(re.escape(a) for a in alts) + ")", r"<mark>\1</mark>", out)


def _sparkify(stories: list[dict]) -> None:
    for c in stories:
        color = "var(--orange)" if c["neg_share"] >= 0.3 else None
        c["spark_svg"] = charts.sparkline(c["spark"], theme="site", color=color)


# --------------------------------------------------------------------
# pages
# --------------------------------------------------------------------

def overview_page(db_path: str = DEFAULT_DB_PATH, lang: str = "zh",
                  window: str = views.DEFAULT_WINDOW, sub: str = "", kw: str = "") -> dict:
    data = _load(db_path)
    try:
        now = datetime.now(timezone.utc)
        sub_id = _int(sub)
        scoped, subscription = data.scope(sub_id)
        scope_name = subscription.name if subscription else kw
        sit = views.situation(scoped if subscription else views.in_scope(scoped, kw),
                              keyword="", window=window, now=now)
        sit.keyword = scope_name
        ctx = shell("/", lang, {"window": sit.window, "sub": sub_id, "kw": kw}, tz=data.tz)
        lang = ctx["lang"]
        _sparkify(sit.stories)
        chart_days = max(sit.days, 14)
        pool = scoped if subscription else views.in_scope(scoped, kw)
        volume = views.daily_series(pool, chart_days, now)
        recent = [i for i in pool if i.published_at and views._aware(i.published_at) >= now - timedelta(days=chart_days)]
        sentiment_series = views.daily_sentiment(views.score_items(recent), chart_days, now)
        days_in_chart = {d for d, _ in volume}
        notes = [a for a in data.ws.annotations() if a["day"] in days_in_chart]
        marks = {a["day"]: n for n, a in enumerate(notes, 1)}
        ratio = sit.volume_ratio
        if lang == "en":
            short = (f"{sit.count:,} mentions in {sit.window}"
                     + (f", {ratio:.1f}× baseline" if ratio is not None else ", no baseline yet"))
            baseline_note = (f"Baseline = mean daily mentions over the {views.BASELINE_DAYS} days before "
                             "the window × window days. Sources with no history before the window are "
                             "excluded from the ratio (counted in every other number).")
        else:
            short = (f"{sit.window} 内 {sit.count:,} 条提及"
                     + (f"，为基线的 {ratio:.1f} 倍" if ratio is not None else "，尚无基线"))
            baseline_note = (f"基线＝本窗口之前 {views.BASELINE_DAYS} 天的日均提及 × 窗口天数。窗口前没有历史的"
                             "新来源不计入倍数（其余所有数字照常计入）。")
        new_n = sum(n for _, n in sit.new_sources)
        new_src_note = (f"{new_n} from newly connected sources: not comparable with the previous window"
                        if lang == "en" else f"其中 {new_n} 条来自新接入来源，与上一窗口不可比")
        triage = data.ws.triage_map()
        todo = sum(1 for v in triage.values() if v["status"] == "todo")
        ctx.update({
            "empty_store": not data.all_items,
            "sit": sit,
            "sub_id": sub_id,
            "subs": data.subs,
            "kw": kw,
            "muted": data.muted,
            "todo": todo,
            "new_src_note": new_src_note,
            "headline": i18n.HEADLINES[lang][sit.verdict],
            "headline_short": short,
            "reasons": [(k, i18n.reason_text(k, p, lang)) for k, p in sit.reasons],
            "conf_band": "高" if sit.confidence >= 75 else "中" if sit.confidence >= 50 else "低",
            "change": sit.change_vs_previous,
            "kmax": max(sit.count, sit.previous_count, int(sit.baseline_per_window or 0)),
            "receipt": views.receipt(sit),
            "distance": views.distance_to_next(sit),
            "charts": {
                "volume": charts.daily_bars(volume, theme="site", marks=marks),
                "sentiment": charts.sentiment_line(sentiment_series, width=480, height=170, theme="site"),
            },
            "notes": notes,
            "cross": views.source_sentiment_rows(sit),
            "health": views.source_health(data.stats, dict(sit.sources_in_window), now),
            "rules": {
                "min_sample": views.MIN_SAMPLE, "baseline_days": views.BASELINE_DAYS,
                "alert_ratio": views.ALERT_RATIO, "alert_neg": views.ALERT_NEG,
                "elevated_ratio": views.ELEVATED_RATIO, "elevated_neg": views.ELEVATED_NEG,
                "watch_ratio": views.WATCH_RATIO, "watch_neg": views.WATCH_NEG,
            },
            "baseline_note": baseline_note,
            "quality_zh": QUALITY_ZH,
        })
        return ctx
    finally:
        data.ws.close()


def _view_key(params: dict) -> tuple:
    """Filters as compared for 'is this saved view the one on screen' (window defaults to 30d)."""
    return tuple(str(params.get(k) or ("30d" if k == "window" else "")) for k in Workspace.VIEW_PARAMS)


def _live_left(ws: Workspace) -> int | None:
    """Live web searches this sandbox visitor has left; None where the quota does not apply."""
    if not sandbox_mode():
        return None
    from .actions import LIVE_QUOTA

    return max(0, LIVE_QUOTA - int(ws.get_setting("live_searches", "0") or 0))


def _has_cjk(text: str) -> bool:
    return any("\u3040" <= ch <= "\u30ff" or "\u3400" <= ch <= "\u9fff" or "\uac00" <= ch <= "\ud7af"
               for ch in text)


def _filtered_mentions(data: _Loaded, db_path: str, q: str, src: str, pol: str, window: str,
                       sub_id: int | None, status: str) -> dict:
    """Shared by the mentions page and the CSV export: one filter path."""
    now = datetime.now(timezone.utc)
    pool, subscription = data.scope(sub_id)
    start = now - timedelta(days=views.WINDOWS[window])
    pool = [i for i in pool if i.published_at and views._aware(i.published_at) >= start]
    snippets: dict[str, str] = {}
    if q:
        api._ensure_search_index(db_path, data.all_items)
        conn = search.connect(db_path)
        try:
            hits = search.search(conn, q, limit=5000)
        finally:
            conn.close()
        order = {h.item_key: n for n, h in enumerate(hits)}
        snippets = {h.item_key: h.snippet for h in hits}
        if _has_cjk(q):
            # FTS5's tokenizer keeps a run of CJK characters as one token, so a
            # name inside a sentence never matches; fall back to plain substring.
            terms = [t.lower() for t in q.split()]
            for i in pool:
                hay = f"{i.title} {i.text}".lower()
                if item_key(i) not in order and all(t in hay for t in terms):
                    order[item_key(i)] = len(order)
        pool = sorted((i for i in pool if item_key(i) in order), key=lambda i: order[item_key(i)])
    if src:
        pool = [i for i in pool if i.source == src]
    triage = data.ws.triage_map()
    scored = views.score_items(pool)
    pol_counts = Counter(s.polarity for s in scored)
    if pol in ("pos", "neu", "neg"):
        scored = [s for s in scored if s.polarity == pol]
    status_of = {item_key(s.item): triage.get(item_key(s.item), {}).get("status", "new") for s in scored}
    status_counts = Counter(status_of.values())
    if status in ("new", *TRIAGE_STATUSES):
        scored = [s for s in scored if status_of[item_key(s.item)] == status]
    elif status != "all":
        # default inbox view hides what the operator already ignored
        scored = [s for s in scored if status_of[item_key(s.item)] != "ignored"]
    return {"scored": scored, "snippets": snippets, "triage": triage, "subscription": subscription,
            "pol_counts": pol_counts, "status_counts": status_counts, "pool": pool}


def _norm_mention_params(window: str, pol: str, status: str) -> tuple[str, str, str]:
    window = window if window in views.WINDOWS else "30d"
    pol = pol if pol in ("pos", "neu", "neg") else ""
    status = status if status in ("new", "all", *TRIAGE_STATUSES) else ""
    return window, pol, status


def mentions_page(db_path: str = DEFAULT_DB_PATH, lang: str = "zh", q: str = "", src: str = "",
                  pol: str = "", window: str = "30d", sub: str = "", status: str = "",
                  page: str = "", limit: int = MENTIONS_PAGE_SIZE) -> dict:
    window, pol, status = _norm_mention_params(window, pol, status)
    sub_id = _int(sub)
    data = _load(db_path)
    try:
        f = _filtered_mentions(data, db_path, q, src, pol, window, sub_id, status)
        params = {"q": q, "src": src, "pol": pol, "window": window, "sub": sub_id, "status": status}
        ctx = shell("/mentions", lang, params, tz=data.tz)
        terms = re.findall(r"\w+", q)
        if f["subscription"]:
            terms += f["subscription"].any_terms + f["subscription"].all_terms
        total = len(f["scored"])
        pages = max(1, -(-total // limit))
        page_no = min(max(_int(page, 1) or 1, 1), pages)
        start = (page_no - 1) * limit
        rows = []
        for s in f["scored"][start:start + limit]:
            it = s.item
            key = item_key(it)
            snip = f["snippets"].get(key)
            if snip and views.excerpt(snip, 400).strip(" .") != views.display_title(it, 400).strip(" ."):
                snippet = re.sub(r"\[([^\]]*)\]", r"<mark>\1</mark>", html.escape(views.excerpt(snip, 260)))
            else:
                body = views.excerpt(it.text, 220) if it.title.strip() else ""
                snippet = mark(body, terms) if body else ""
            tri = f["triage"].get(key, {})
            rows.append({
                "key": key, "title": mark(views.heading_title(it), terms), "snippet": snippet,
                "url": it.url, "source": it.source, "author": it.author,
                "when": ctx["when"](it.published_at),
                "score": s.score, "pol": s.polarity,
                "status": tri.get("status", "new"), "tags": tri.get("tags", []), "note": tri.get("note", ""),
            })
        ctx.update({
            "rows": rows, "shown": total, "sources": sorted({i.source for i in data.items}),
            "src": src, "pol": pol, "window": window, "status": status, "sub_id": sub_id,
            "subs": data.subs, "muted": data.muted, "live_left": _live_left(data.ws),
            "views": [dict(v, url=ctx["url"]("/mentions", **v["params"]),
                           current=_view_key(v["params"]) == _view_key(params))
                      for v in data.ws.saved_views()],
            "counts": {k: f["pol_counts"].get(k, 0) for k in ("pos", "neu", "neg")},
            "status_counts": {k: f["status_counts"].get(k, 0) for k in ("new", *TRIAGE_STATUSES)},
            "back": ctx["url"]("/mentions", **params, page=page_no if page_no > 1 else None),
            "page_no": page_no, "pages": pages, "first": start + 1 if total else 0,
            "last": min(start + limit, total),
            "prev_url": ctx["url"]("/mentions", **params, page=page_no - 1) if page_no > 1 else "",
            "next_url": ctx["url"]("/mentions", **params, page=page_no + 1) if page_no < pages else "",
            "csv_url": "/mentions.csv?" + urlencode({k: v for k, v in params.items() if v not in (None, "")}),
        })
        return ctx
    finally:
        data.ws.close()


def mention_page(db_path: str = DEFAULT_DB_PATH, lang: str = "zh", key: str = "", back: str = "") -> dict:
    """GET /mention?key=source:id - one mention: full text, why its score, triage, history."""
    data = _load(db_path)
    try:
        back = back if back.startswith("/mentions") else "/mentions"
        ctx = shell("/mentions", lang, {"key": key}, tz=data.tz)
        item = next((i for i in data.all_items if item_key(i) == key), None) if key else None
        ctx.update({"key": key, "back": back, "item": None})
        if item is None:
            return ctx
        score = views.sentiment_of(item)
        words: dict[str, list] = {}
        for word, weight, negated in views.sentiment_evidence(item):
            w = words.setdefault(word, [word, 0, negated])
            w[1] += weight
        tri = data.ws.triage_map().get(key, {})
        history = [{"at": ctx["when"](datetime.fromisoformat(r["at"])) if r.get("at") else "",
                    "actor": r["actor"], "action": r["action"],
                    "detail": "; ".join(x for x in r["detail"].split("; ") if not x.startswith(("back=", "key=")))}
                   for r in data.ws.audit_for(f"key={key[:60]}")]
        ctx.update({
            "item": {
                # social posts carry the whole post as the title: headline short, full post once below
                "key": key, "title": views.heading_title(item, 140),
                "text": (item.text.strip() if item.text.strip() != item.title.strip() else "")
                        or (item.title.strip() if len(item.title.strip()) > 140 else ""),
                "url": item.url, "source": item.source, "author": item.author,
                "when": ctx["when"](item.published_at), "muted": item not in data.items,
            },
            "score": score, "pol": views.polarity(score),
            "evidence_pos": sorted((w for w in words.values() if w[1] > 0), key=lambda w: -w[1]),
            "evidence_neg": sorted((w for w in words.values() if w[1] < 0), key=lambda w: w[1]),
            "matched_subs": [sb for sb in data.subs if sb.matches(item)],
            "status": tri.get("status", "new"), "tags": tri.get("tags", []), "note": tri.get("note", ""),
            "history": history,
            "self_url": "/mention?" + urlencode({"key": key, "back": back}),
        })
        return ctx
    finally:
        data.ws.close()


def mentions_csv(db_path: str = DEFAULT_DB_PATH, q: str = "", src: str = "", pol: str = "",
                 window: str = "30d", sub: str = "", status: str = "") -> str:
    """CSV export of exactly what the mentions page shows (same filters)."""
    import csv
    import io

    window, pol, status = _norm_mention_params(window, pol, status)
    data = _load(db_path)
    try:
        f = _filtered_mentions(data, db_path, q, src, pol, window, _int(sub), status)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["item_key", "published_at", "source", "author", "title", "url",
                    "sentiment_score", "sentiment", "sentiment_caliber", "triage_status", "tags", "note"])
        for s in f["scored"]:
            it, key = s.item, item_key(s.item)
            tri = f["triage"].get(key, {})
            w.writerow([csv_cell(v) for v in (
                key, it.published_at.isoformat() if it.published_at else "", it.source, it.author,
                views.display_title(it, 500), it.url, f"{s.score:.4f}", s.polarity,
                "lexicon-estimate", tri.get("status", "new"), ";".join(tri.get("tags", [])),
                tri.get("note", ""))])
        return "﻿" + buf.getvalue()  # BOM: opens cleanly in Excel
    finally:
        data.ws.close()


def events_page(db_path: str = DEFAULT_DB_PATH, lang: str = "zh", window: str = "30d") -> dict:
    data = _load(db_path)
    try:
        now = datetime.now(timezone.utc)
        sit = views.situation(data.items, window=window if window in views.WINDOWS else "30d", now=now)
        ctx = shell("/events", lang, {"window": sit.window}, tz=data.tz)
        _sparkify(sit.stories)
        ctx.update({
            "window": sit.window, "stories": sit.stories, "stories_from": sit.stories_from,
            "spikes": weekly.compute_hot_events(data.items, keyword="", limit=10),
            "volume_svg": charts.daily_bars(views.daily_series(data.items, max(sit.days, 14), now), theme="site"),
        })
        return ctx
    finally:
        data.ws.close()


def compare_page(db_path: str = DEFAULT_DB_PATH, lang: str = "zh", window: str = "7d") -> dict:
    """Share of voice (G3): every subscription side by side, same window, same caliber."""
    data = _load(db_path)
    try:
        now = datetime.now(timezone.utc)
        window = window if window in views.WINDOWS else "7d"
        ctx = shell("/compare", lang, {"window": window}, tz=data.tz)
        rows: list[dict[str, Any]] = []
        for sub in data.subs:
            scoped = [i for i in data.items if sub.matches(i)]
            sit = views.situation(scoped, window=window, now=now, with_stories=False)
            series = [n for _, n in views.daily_series(scoped, max(views.WINDOWS[window], 14), now)]
            rows.append({"sub": sub, "sit": sit,
                         "spark_svg": charts.sparkline(series, width=120, height=28, theme="site")})
        total = sum(r["sit"].count for r in rows)
        for r in rows:
            r["share"] = r["sit"].count / total if total else None
        rows.sort(key=lambda r: -r["sit"].count)
        # Mentions matched by more than one subscription are counted in each:
        # say how many, so shares that sum past 100% of unique mentions are explained.
        in_window = [i for i in data.items if i.published_at
                     and views._aware(i.published_at) >= now - timedelta(days=views.WINDOWS[window])]
        hits = Counter(sum(1 for s in data.subs if s.matches(i)) for i in in_window)
        overlap = sum(n for k, n in hits.items() if k > 1)
        ai_share = ai_answers.recommendation_share(db_path, [s.name for s in data.subs]) if data.subs else None
        ctx.update({"rows": rows, "total": total, "window": window, "overlap": overlap,
                    "subs": data.subs, "ai_share": ai_share if ai_share and ai_share["answers"] else None})
        return ctx
    finally:
        data.ws.close()


def ai_page(db_path: str = DEFAULT_DB_PATH, lang: str = "zh", scope: str = "") -> dict:
    """AI answer visibility (G5) plus the perception gap vs real mentions."""
    data = _load(db_path)
    try:
        scopes = ai_answers.scopes(db_path)
        sub_names = [s.name for s in data.subs]
        if scope not in scopes and scope not in sub_names:
            scope = scopes[0] if scopes else (sub_names[0] if sub_names else "")
        ctx = shell("/ai", lang, {"scope": scope}, tz=data.tz)
        snaps = ai_answers.answers(db_path, scope) if scope else []
        latest_day = snaps[0].day if snaps else None
        latest = [a for a in snaps if a.day == latest_day]
        days = sorted({a.day for a in snaps})
        history = []
        for d in days:
            day_answers = [a for a in snaps if a.day == d]
            alt = next((a for a in day_answers if a.prompt_key == "alternatives"), None)
            history.append({
                "day": d,
                "mean": sum(a.score for a in day_answers) / len(day_answers),
                "rank": alt.rank_in_alternatives if alt else None,
            })
        gap = None
        sub = next((s for s in data.subs if s.name == scope), None)
        if latest and sub is not None:
            scoped = [i for i in data.items if sub.matches(i)]
            sit = views.situation(scoped, window="30d", with_stories=False)
            if sit.count:
                people = sum(s.score for s in sit.current) / sit.count
                model = sum(a.score for a in latest) / len(latest)
                gap = {"people": people, "model": model, "delta": model - people, "n": sit.count}
        ctx.update({
            "scope": scope, "scopes": sorted(set(scopes) | set(sub_names)), "latest": latest,
            "latest_day": latest_day, "history": history, "gap": gap,
            "llm": llm_layer.llm_available(), "model": llm_layer.model_name(),
            "prompt_words": PROMPT_WORDS, "prompts": ai_answers.PROMPTS,
        })
        return ctx
    finally:
        data.ws.close()


def alerts_page(db_path: str = DEFAULT_DB_PATH, lang: str = "zh", backtest: str = "") -> dict:
    data = _load(db_path)
    try:
        ctx = shell("/alerts", lang, {}, tz=data.tz)
        board = alerting.current_levels(data.all_items, data.ws)
        names = {s.id: s.name for s in data.subs}
        replay = None
        rule = next((r for r in data.ws.alert_rules() if r.id == _int(backtest)), None) if backtest else None
        if rule is not None:
            replay = alerting.backtest(data.all_items, data.ws, rule)
            replay["rule"] = rule
            for f in replay["fires"]:
                f["when"] = ctx["when"](f["at"])
                f["why"] = [i18n.reason_text(k, prm, lang) for k, prm in f["reasons"]]
        ctx["replay"] = replay
        ctx.update({
            "board": board, "rules": data.ws.alert_rules(), "log": data.ws.alert_log(50),
            "subs": data.subs, "sub_names": names, "levels": LEVELS,
            "outcome_words": OUTCOME_WORDS, "dedupe_hours": alerting.DEDUPE_HOURS,
            "channel_names": alerting.CHANNEL_NAMES, "smtp_on": alerting.smtp_configured(),
        })
        return ctx
    finally:
        data.ws.close()


def subscriptions_page(db_path: str = DEFAULT_DB_PATH, lang: str = "zh", edit: str = "",
                       name: str = "", any_terms: str = "", all_terms: str = "",
                       exclude_terms: str = "", sources: str = "", preview: str = "") -> dict:
    """Subscriptions + query builder (G2) with a live 7-day hit preview."""
    data = _load(db_path)
    try:
        now = datetime.now(timezone.utc)
        ctx = shell("/subscriptions", lang, {}, tz=data.tz)
        editing = data.ws.subscription(_int(edit, 0) or 0) if edit else None
        if preview or not editing:
            from ..workspace import split_terms

            draft = Subscription(
                id=editing.id if editing else None, name=name,
                any_terms=split_terms(any_terms), all_terms=split_terms(all_terms),
                exclude_terms=split_terms(exclude_terms),
                sources=[s for s in split_terms(sources)],
            )
        else:
            draft = editing
        week = [i for i in data.items if i.published_at and views._aware(i.published_at) >= now - timedelta(days=7)]
        preview_rows = None
        if preview and (draft.any_terms or draft.all_terms):
            hits = [i for i in week if draft.matches(i)]
            excluded = 0
            if draft.exclude_terms:
                loose = Subscription(None, "", draft.any_terms, draft.all_terms, [], draft.sources)
                excluded = sum(1 for i in week if loose.matches(i)) - len(hits)
            terms = draft.any_terms + draft.all_terms
            preview_rows = {
                "count": len(hits), "excluded": excluded,
                "samples": [{"title": mark(views.heading_title(i), terms), "url": i.url, "source": i.source}
                            for i in hits[:3]],
            }
        table = []
        for s in data.subs:
            scoped = [i for i in week if s.matches(i)]
            sit = views.situation([i for i in data.items if s.matches(i)], window="24h", now=now, with_stories=False)
            table.append({"sub": s, "week": len(scoped), "verdict": sit.verdict})
        ctx.update({
            "table": table, "draft": draft, "preview": preview_rows,
            "all_sources": sorted({i.source for i in data.all_items}),
            "editing": editing is not None,
        })
        return ctx
    finally:
        data.ws.close()


def sources_page(db_path: str = DEFAULT_DB_PATH, lang: str = "zh", config_dir: str = "configs") -> dict:
    """Sources: switches, collect now, built-in schedule, run log, import, blind spots."""
    from ..collect import BLIND_SPOTS, DEFAULT_ENABLED, available_sources, search_terms

    data = _load(db_path)
    try:
        ctx = shell("/sources", lang, {}, tz=data.tz)
        now = datetime.now(timezone.utc)
        sources = available_sources(config_dir)
        enabled = set(data.ws.enabled_sources([s["name"] for s in sources], DEFAULT_ENABLED))
        stats = {s["source"]: s for s in views.source_health(data.stats, {}, now)}
        runs = data.ws.collection_runs(200)
        last_run: dict[str, dict] = {}
        for r in runs:
            last_run.setdefault(r["source"], r)
        for s in sources:
            s["enabled"] = s["name"] in enabled
            s["health"] = stats.get(s["name"])
            s["last_run"] = last_run.get(s["name"])
        last = data.ws.get_setting("last_collection_at")
        ctx.update({
            "sources": sources, "terms": search_terms(data.ws), "runs": runs[:30],
            "auto_collect": data.ws.get_setting("auto_collect", "0") == "1",
            "interval": data.ws.get_setting("collect_interval_minutes", "60"),
            "retention": data.ws.get_setting("retention_days", ""),
            "last_collection_age": (now - datetime.fromisoformat(last)).total_seconds() / 3600 if last else None,
            "blind_spots": BLIND_SPOTS, "subs": data.subs,
        })
        return ctx
    finally:
        data.ws.close()


def briefs_page(db_path: str = DEFAULT_DB_PATH, lang: str = "zh") -> dict:
    data = _load(db_path)
    try:
        ctx = shell("/briefs", lang, {}, tz=data.tz)
        ctx.update(api.briefs(db_path))
        ctx["subs"] = data.subs
        return ctx
    finally:
        data.ws.close()


def settings_page(db_path: str = DEFAULT_DB_PATH, lang: str = "zh") -> dict:
    data = _load(db_path)
    try:
        ctx = shell("/settings", lang, {}, tz=data.tz)
        ctx.update({
            "data": api.settings(db_path),
            "db_path": db_path,  # the template shows it to admins only
            "health": views.source_health(data.stats, {}, datetime.now(timezone.utc)),
            "llm": llm_layer.llm_available(),
            "mutes": data.ws.mute_rows(),
            "notes": data.ws.annotations(),
            "audit": data.ws.audit_log(50),
            "audit_check": data.ws.verify_audit(),
            "audit_head": data.ws.audit_head(),
            "auth_on": bool(os.environ.get("ECHOWATCH_PASSWORD")),
            "retention": data.ws.get_setting("retention_days", ""),
            "muted": data.muted,
            "caliber_version": views.CALIBER_VERSION,
            "tz_choices": TZ_CHOICES, "tz_name": display_tz_name(data.ws),
            "smtp_on": alerting.smtp_configured(),
        })
        return ctx
    finally:
        data.ws.close()


#: (path, context builder, template) - the HTML table create_app() binds.
PAGES = [
    ("/", overview_page, "overview.html"),
    ("/mentions", mentions_page, "mentions.html"),
    ("/mention", mention_page, "mention.html"),
    ("/events", events_page, "events.html"),
    ("/compare", compare_page, "compare.html"),
    ("/ai", ai_page, "ai.html"),
    ("/alerts", alerts_page, "alerts.html"),
    ("/subscriptions", subscriptions_page, "subscriptions.html"),
    ("/sources", sources_page, "sources.html"),
    ("/briefs", briefs_page, "briefs.html"),
    ("/settings", settings_page, "settings.html"),
]
