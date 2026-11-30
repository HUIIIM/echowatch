"""Periodic brief renderer.

Renders a single-file brief (Markdown or HTML) for one keyword from
mentions already stored in SQLite: period volume, daily trend, source
mix, hot events and top mentions. The hot-event computation defined
here also backs the MCP `hot_events` tool, so the brief and the agent
API always agree on what counts as "hot".

Every brief carries the vertciti footer (feature-parity matrix row
D7): each brief a user generates and shares is also a brand surface.
"""

from __future__ import annotations

import html
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import median

from .. import charts
from ..analysis.cross import cross_analysis
from ..analysis.sentiment import backend_name, score_item
from ..models import Item
from ..store import Store

FOOTER_TEXT = "Built by vertciti \u2014 AI agent infrastructure"
FOOTER_URL = "https://vertciti.com"

_PERIOD_RE = re.compile(r"^(\d+)\s*(h|d|w)$", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def parse_period(period: str) -> int:
    """Parse a period string ("24h", "7d", "2w") into a number of days."""
    m = _PERIOD_RE.match(period.strip())
    if not m:
        raise ValueError(
            f"Unrecognized period {period!r}; use e.g. '24h', '7d', '30d'."
        )
    n, unit = int(m.group(1)), m.group(2).lower()
    if unit == "h":
        return max(1, round(n / 24))
    if unit == "w":
        return n * 7
    return n


def _aware(dt: datetime | None) -> datetime:
    """UTC-aware copy; an undated item sorts first (callers filter undated items out beforehand)."""
    if dt is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def matches_keyword(item: Item, keyword: str) -> bool:
    """Whole-token, case-insensitive keyword match over title + text.

    Token (not substring) matching, so the keyword "AI" does not match
    the word "said". A multi-word keyword requires every token present.
    An empty keyword matches everything. These are the same semantics
    the FTS5 search layer uses (ANDed quoted terms).
    """
    kw_tokens = _TOKEN_RE.findall(keyword.lower())
    if not kw_tokens:
        return True
    tokens = set(_TOKEN_RE.findall((item.title + " " + item.text).lower()))
    return all(t in tokens for t in kw_tokens)


def compute_hot_events(
    items: list[Item], keyword: str = "", limit: int = 10
) -> list[dict]:
    """Volume-spike events, one per calendar date (UTC).

    For each date that has mentions, the baseline is the median daily
    count over all *other* calendar days in the span covered by the
    (keyword-filtered) items, zero-filled. The baseline is floored at
    1.0 so a lone busy day reports ratio == its count instead of
    infinity. A date is an event when it has >= 2 mentions and its
    ratio vs baseline is >= 1.5. Events are sorted by ratio, then by
    mention count, descending.
    """
    matched = [
        i
        for i in items
        if i.published_at is not None and matches_keyword(i, keyword)
    ]
    if not matched:
        return []
    by_day: dict = {}
    for item in matched:
        day = _aware(item.published_at).date()
        by_day.setdefault(day, []).append(item)
    first, last = min(by_day), max(by_day)
    span_days = (last - first).days + 1
    counts = []
    for offset in range(span_days):
        day = first + timedelta(days=offset)
        counts.append(len(by_day.get(day, [])))
    events: list[dict] = []
    for idx, day in enumerate(
        first + timedelta(days=k) for k in range(span_days)
    ):
        todays = by_day.get(day, [])
        if len(todays) < 2:
            continue
        others = counts[:idx] + counts[idx + 1 :]
        baseline = float(median(others)) if others else 0.0
        ratio = len(todays) / max(baseline, 1.0)
        if ratio < 1.5:
            continue
        events.append(
            {
                "label": f"{day.isoformat()} volume spike",
                "date": day.isoformat(),
                "mentions": len(todays),
                "baseline": baseline,
                "ratio_vs_baseline": round(ratio, 2),
                "sources": dict(Counter(i.source for i in todays)),
                "top_titles": [i.title for i in todays[:3]],
            }
        )
    events.sort(key=lambda e: (e["ratio_vs_baseline"], e["mentions"]), reverse=True)
    return events[:limit]


@dataclass
class BriefData:
    keyword: str
    period_days: int
    start: datetime
    end: datetime
    total: int
    daily: list  # [(iso date, count), ...] zero-filled, oldest first
    sources: list  # [(source, count), ...] count desc
    top_mentions: list  # [Item, ...] newest first
    hot_events: list  # [dict, ...] from compute_hot_events
    sentiment_mean: float | None = None  # mean score over the period, None if empty
    sentiment_backend: str = "lexicon"
    sentiment_daily: list = field(default_factory=list)  # [(iso date, mean|None)] aligned with daily
    cross: dict | None = None  # analysis.cross.cross_analysis over the period items


def build_brief_data(
    store: Store,
    keyword: str,
    days: int = 7,
    now: datetime | None = None,
    top_n: int = 10,
) -> BriefData:
    """Aggregate everything a brief needs from the store, honestly.

    Only items with a publish time inside [now - days, now] count.
    Sentiment is the mean of the wired backend's per-item scores
    (lexicon baseline unless an LLM key is configured); the backend
    name travels with the number so the brief never overclaims.
    """
    now = _aware(now) if now else datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    in_period = []
    for item in store.fetch_all():
        if item.published_at is None:
            continue
        pub = _aware(item.published_at)
        if start <= pub <= now and matches_keyword(item, keyword):
            in_period.append(item)
    per_day: Counter = Counter(
        _aware(i.published_at).date().isoformat() for i in in_period
    )
    daily = []
    day = start.date()
    while day <= now.date():
        daily.append((day.isoformat(), per_day.get(day.isoformat(), 0)))
        day += timedelta(days=1)
    sources = Counter(i.source for i in in_period).most_common()
    top = sorted(
        in_period, key=lambda i: _aware(i.published_at), reverse=True
    )[:top_n]
    scored = [(i, score_item(i)) for i in in_period]
    sentiment_mean = (
        round(sum(sc for _, sc in scored) / len(scored), 4) if scored else None
    )
    scores_by_day: dict[str, list[float]] = {}
    for item, sc in scored:
        scores_by_day.setdefault(
            _aware(item.published_at).date().isoformat(), []
        ).append(sc)
    sentiment_daily = [
        (
            day_iso,
            round(sum(scores_by_day[day_iso]) / len(scores_by_day[day_iso]), 4)
            if day_iso in scores_by_day
            else None,
        )
        for day_iso, _count in daily
    ]
    return BriefData(
        keyword=keyword,
        period_days=days,
        start=start,
        end=now,
        total=len(in_period),
        daily=daily,
        sources=sources,
        top_mentions=top,
        hot_events=compute_hot_events(in_period, keyword="", limit=3),
        sentiment_mean=sentiment_mean,
        sentiment_backend=backend_name(),
        sentiment_daily=sentiment_daily,
        cross=cross_analysis(in_period, scores=[sc for _, sc in scored]),
    )


def _bar(count: int, max_count: int, width: int = 24) -> str:
    if max_count <= 0 or count <= 0:
        return ""
    return "#" * max(1, round(count / max_count * width))


def _cross_markdown(cross: dict | None) -> list[str]:
    """Markdown lines for the Cross analysis section (brief + legacy)."""
    if not cross:
        return ["Cross analysis unavailable for this brief."]
    out = ["### Source x sentiment", ""]
    if cross["source_sentiment"]:
        out += ["| Source | Mentions | Mean sentiment | +/0/- |",
                "| --- | ---: | ---: | ---: |"]
        for r in cross["source_sentiment"]:
            out.append(
                f"| {r['source']} | {r['mentions']} | {r['mean']:+.3f} | "
                f"{r['positive']}/{r['neutral']}/{r['negative']} |"
            )
    else:
        out.append("No mentions in this period.")
    out += ["", "### Top source-days", ""]
    if cross["source_day_top"]:
        out += ["| Source | Date | Mentions |", "| --- | --- | ---: |"]
        for r in cross["source_day_top"][:5]:
            out.append(f"| {r['source']} | {r['date']} | {r['mentions']} |")
    else:
        out.append("No dated mentions in this period.")
    out += ["", "### Top stories by spread", ""]
    if cross["top_stories"]:
        for r in cross["top_stories"][:5]:
            mix = " \u00b7 ".join(
                f"{src} {n}" for src, n in sorted(r["sources"].items())
            )
            out.append(
                f"- **{r['label']}** \u2014 {r['mentions']} mentions "
                f"across {r['source_count']} sources ({mix})"
            )
    else:
        out.append("- No multi-mention stories in this period.")
    out += ["", "### Keyword co-occurrence (titles)", ""]
    if cross["keyword_pairs"]:
        out += ["| Pair | Titles together |", "| --- | ---: |"]
        for r in cross["keyword_pairs"][:10]:
            out.append(f"| {' + '.join(r['pair'])} | {r['titles']} |")
    else:
        out.append("No repeated headline word pairs in this period.")
    return out


def render_brief_markdown(data: BriefData) -> str:
    kw = data.keyword or "(all keywords)"
    lines = [
        f'# EchoWatch brief \u2014 "{kw}" (last {data.period_days} days)',
        "",
        f"Generated {data.end.strftime('%Y-%m-%d %H:%M')} UTC "
        f"\u00b7 Window {data.start.date().isoformat()} \u2192 "
        f"{data.end.date().isoformat()} \u00b7 Source: local EchoWatch store",
        "",
        "## Overview",
        "",
        f"- Mentions in period: **{data.total}**",
        f"- Active days: **{sum(1 for _, c in data.daily if c > 0)}** "
        f"of {len(data.daily)}",
    ]
    if data.sources:
        top_src, top_n = data.sources[0]
        lines.append(f"- Top source: **{top_src}** ({top_n})")
    lines += [
        f"- Sentiment mean: **{data.sentiment_mean:+.3f}** "
        f"(backend: {data.sentiment_backend})"
        if data.sentiment_mean is not None
        else "- Sentiment: no mentions in period to score.",
        "",
        "## Daily trend",
        "",
        "| Date | Mentions | |",
        "| --- | ---: | --- |",
    ]
    max_count = max((c for _, c in data.daily), default=0)
    for date_iso, count in data.daily:
        lines.append(f"| {date_iso} | {count} | {_bar(count, max_count)} |")
    lines += ["", "## Sources", "", "| Source | Mentions |", "| --- | ---: |"]
    for source, count in data.sources:
        lines.append(f"| {source} | {count} |")
    if not data.sources:
        lines.append("| (none in period) | 0 |")
    lines += ["", "## Cross analysis", ""]
    lines += _cross_markdown(data.cross)
    lines += ["", "## Hot events", ""]
    if data.hot_events:
        for ev in data.hot_events:
            titles = "; ".join(ev["top_titles"])
            lines.append(
                f"- **{ev['label']}** \u2014 {ev['mentions']} mentions "
                f"(baseline {ev['baseline']}, "
                f"{ev['ratio_vs_baseline']}x). Top: {titles}"
            )
    else:
        lines.append("- No volume spikes in this period.")
    lines += ["", "## Top mentions", ""]
    if data.top_mentions:
        for i, item in enumerate(data.top_mentions, 1):
            pub = _aware(item.published_at).strftime("%Y-%m-%d %H:%M")
            author = f" \u00b7 {item.author}" if item.author else ""
            lines.append(
                f"{i}. [{item.title}]({item.url}) \u2014 {item.source} "
                f"\u00b7 {pub} UTC{author}"
            )
    else:
        lines.append("No mentions in this period.")
    lines += [
        "",
        "---",
        "",
        f"{FOOTER_TEXT} \u00b7 [vertciti.com]({FOOTER_URL})",
        "",
    ]
    return "\n".join(lines)


def _cross_html(cross: dict | None) -> str:
    """HTML for the Cross analysis section (tables; charts live in the
    Daily trend / Sources sections above)."""
    if not cross:
        return "<p>Cross analysis unavailable for this brief.</p>"
    parts = ["<h3>Source x sentiment</h3>"]
    if cross["source_sentiment"]:
        rows = "\n".join(
            f"<tr><td>{html.escape(r['source'])}</td><td>{r['mentions']}</td>"
            f"<td>{r['mean']:+.3f}</td>"
            f"<td>{r['positive']}/{r['neutral']}/{r['negative']}</td></tr>"
            for r in cross["source_sentiment"]
        )
        parts.append(
            "<table>\n<tr><th>Source</th><th>Mentions</th>"
            "<th>Mean sentiment</th><th>+/0/-</th></tr>\n"
            + rows
            + "\n</table>"
        )
    else:
        parts.append("<p>No mentions in this period.</p>")
    parts.append("<h3>Top source-days</h3>")
    if cross["source_day_top"]:
        rows = "\n".join(
            f"<tr><td>{html.escape(r['source'])}</td><td>{r['date']}</td>"
            f"<td>{r['mentions']}</td></tr>"
            for r in cross["source_day_top"][:5]
        )
        parts.append(
            "<table>\n<tr><th>Source</th><th>Date</th><th>Mentions</th></tr>\n"
            + rows
            + "\n</table>"
        )
    else:
        parts.append("<p>No dated mentions in this period.</p>")
    parts.append("<h3>Top stories by spread</h3>")
    if cross["top_stories"]:
        items = "\n".join(
            f"<li><strong>{html.escape(r['label'])}</strong> \u2014 "
            f"{r['mentions']} mentions across {r['source_count']} sources ("
            + html.escape(
                "; ".join(
                    f"{src} {n}" for src, n in sorted(r["sources"].items())
                )
            )
            + ")</li>"
            for r in cross["top_stories"][:5]
        )
        parts.append("<ul>\n" + items + "\n</ul>")
    else:
        parts.append("<p>No multi-mention stories in this period.</p>")
    parts.append("<h3>Keyword co-occurrence (titles)</h3>")
    if cross["keyword_pairs"]:
        rows = "\n".join(
            f"<tr><td>{html.escape(' + '.join(r['pair']))}</td>"
            f"<td>{r['titles']}</td></tr>"
            for r in cross["keyword_pairs"][:10]
        )
        parts.append(
            "<table>\n<tr><th>Pair</th><th>Titles together</th></tr>\n"
            + rows
            + "\n</table>"
        )
    else:
        parts.append("<p>No repeated headline word pairs in this period.</p>")
    return "\n".join(parts)


def render_brief_html(data: BriefData) -> str:
    kw = html.escape(data.keyword or "(all keywords)")
    max_count = max((c for _, c in data.daily), default=0)
    daily_rows = "\n".join(
        f"<tr><td>{d}</td><td>{c}</td>"
        f'<td><div class="bar" style="width:{(c / max_count * 100) if max_count else 0:.0f}%"></div></td></tr>'
        for d, c in data.daily
    )
    source_rows = "\n".join(
        f"<tr><td>{html.escape(s)}</td><td>{c}</td></tr>"
        for s, c in data.sources
    )
    if data.sentiment_mean is not None:
        sentiment_li = (
            f"<li>Sentiment mean: <strong>{data.sentiment_mean:+.3f}</strong> "
            f"(backend: {html.escape(data.sentiment_backend)})</li>"
        )
    else:
        sentiment_li = "<li>Sentiment: no mentions in period to score.</li>"
    if data.hot_events:
        events_html = "\n".join(
            f"<li><strong>{html.escape(ev['label'])}</strong> \u2014 "
            f"{ev['mentions']} mentions (baseline {ev['baseline']}, "
            f"{ev['ratio_vs_baseline']}x). Top: "
            f"{html.escape('; '.join(ev['top_titles']))}</li>"
            for ev in data.hot_events
        )
    else:
        events_html = "<li>No volume spikes in this period.</li>"
    if data.top_mentions:
        mentions_html = "\n".join(
            f'<li><a href="{html.escape(i.url, quote=True)}">'
            f"{html.escape(i.title)}</a> \u2014 {html.escape(i.source)} "
            f"\u00b7 {_aware(i.published_at).strftime('%Y-%m-%d %H:%M')} UTC"
            + (f" \u00b7 {html.escape(i.author)}" if i.author else "")
            + "</li>"
            for i in data.top_mentions
        )
    else:
        mentions_html = "<li>No mentions in this period.</li>"
    active_days = sum(1 for _, c in data.daily if c > 0)
    daily_svg = charts.daily_bars(data.daily)
    sentiment_svg = charts.sentiment_line(
        data.sentiment_daily or [(d, None) for d, _ in data.daily]
    )
    source_svg = charts.source_bars(data.sources)
    cross_html = _cross_html(data.cross)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>EchoWatch brief \u2014 {kw}</title>
<style>
body {{ font-family: -apple-system, "Segoe UI", Helvetica, Arial, sans-serif;
       max-width: 760px; margin: 2rem auto; padding: 0 1rem; color: #1a1a1a; }}
h1 {{ font-size: 1.4rem; }} h2 {{ font-size: 1.1rem; margin-top: 1.6rem; }}
table {{ border-collapse: collapse; }} td, th {{ padding: 2px 10px 2px 0; }}
.bar {{ background: #000000; height: 10px; min-width: 2px; }}
footer {{ margin-top: 2.5rem; border-top: 1px solid #ddd; padding-top: .6rem;
         color: #555; font-size: .85rem; }}
</style>
</head>
<body>
<h1>EchoWatch brief \u2014 "{kw}" (last {data.period_days} days)</h1>
<p>Generated {data.end.strftime('%Y-%m-%d %H:%M')} UTC \u00b7 Window
{data.start.date().isoformat()} \u2192 {data.end.date().isoformat()}
\u00b7 Source: local EchoWatch store</p>
<h2>Overview</h2>
<ul>
<li>Mentions in period: <strong>{data.total}</strong></li>
<li>Active days: <strong>{active_days}</strong> of {len(data.daily)}</li>
{sentiment_li}
</ul>
<h2>Daily trend</h2>
<table>
<tr><th>Date</th><th>Mentions</th><th></th></tr>
{daily_rows}
</table>
{daily_svg}
<h3>Sentiment trend</h3>
{sentiment_svg}
<h2>Sources</h2>
<table>
<tr><th>Source</th><th>Mentions</th></tr>
{source_rows}
</table>
{source_svg}
<h2>Cross analysis</h2>
{cross_html}
<h2>Hot events</h2>
<ul>
{events_html}
</ul>
<h2>Top mentions</h2>
<ol>
{mentions_html}
</ol>
<footer>{FOOTER_TEXT} \u00b7 <a href="{FOOTER_URL}">{FOOTER_URL}</a></footer>
</body>
</html>
"""


def render_brief(
    store: Store, keyword: str, period: str = "7d", fmt: str = "markdown"
) -> str:
    """Render a brief for `keyword` over `period` from the store."""
    data = build_brief_data(store, keyword, days=parse_period(period))
    if fmt == "markdown":
        return render_brief_markdown(data)
    if fmt == "html":
        return render_brief_html(data)
    raise ValueError(f"Unknown brief format {fmt!r}; use 'markdown' or 'html'.")


def render_weekly_report(keyword: str, items: list[Item]) -> str:
    """Render the weekly markdown report for `keyword` from its mentions.

    Kept from the original stub: renders from an explicit item list
    rather than a store. The window is the span covered by the items.
    """
    dated = [i for i in items if i.published_at is not None]
    matched = [i for i in dated if matches_keyword(i, keyword)]
    if matched:
        end = max(_aware(i.published_at) for i in matched)
        start = min(_aware(i.published_at) for i in matched)
        days = max(1, (end.date() - start.date()).days + 1)
    else:
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=7)
        days = 7
    per_day: Counter = Counter(
        _aware(i.published_at).date().isoformat() for i in matched
    )
    daily = []
    day = start.date()
    while day <= end.date():
        daily.append((day.isoformat(), per_day.get(day.isoformat(), 0)))
        day += timedelta(days=1)
    scored = [(i, score_item(i)) for i in matched]
    scores_by_day: dict[str, list[float]] = {}
    for item, sc in scored:
        scores_by_day.setdefault(
            _aware(item.published_at).date().isoformat(), []
        ).append(sc)
    data = BriefData(
        keyword=keyword,
        period_days=days,
        start=start,
        end=end,
        total=len(matched),
        daily=daily,
        sources=Counter(i.source for i in matched).most_common(),
        top_mentions=sorted(
            matched, key=lambda i: _aware(i.published_at), reverse=True
        )[:10],
        hot_events=compute_hot_events(matched, keyword="", limit=3),
        sentiment_mean=(
            round(sum(sc for _, sc in scored) / len(scored), 4)
            if scored
            else None
        ),
        sentiment_backend=backend_name(),
        sentiment_daily=[
            (
                day_iso,
                round(
                    sum(scores_by_day[day_iso]) / len(scores_by_day[day_iso]),
                    4,
                )
                if day_iso in scores_by_day
                else None,
            )
            for day_iso, _count in daily
        ],
        cross=cross_analysis(matched, scores=[sc for _, sc in scored]),
    )
    return render_brief_markdown(data)
