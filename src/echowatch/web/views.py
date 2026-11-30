"""Situation model behind the dashboard pages.

Pure functions over a list of stored items: no I/O, no framework, so
every number the dashboard prints is testable without a server. The
page layer (app.py + templates) only formats what is computed here.

Product logic, carried over from the vertciti DealDesk spec:

* Verdict first. Zone 1 answers one question - "do I need to act on
  this right now?" - with one of five words: calm / watch / elevated /
  alert, or insufficient data when the sample cannot carry a verdict.
  The rules are fixed thresholds printed verbatim in Zone 7, not a
  model, so the verdict can always be traced back to its inputs.
* Confidence is evidence quality, not recommendation strength. It
  answers "how hard is the evidence?" (sample size, source spread,
  sentiment backend, freshness), never "how bad is it?".
* Every number carries a caliber: measured (exact counts from the
  store), estimated (lexicon sentiment, heuristic clustering), or
  pending (not wired yet). Unknown renders as "—", never as 0.

Sentiment on the live dashboard always uses the lexicon baseline, even
when an LLM key is configured: a page view must not fan out one paid
model call per mention. LLM-scored sentiment lives in briefs and the
MCP tools, where it is labeled as such. The caliber says so.
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from ..analysis.cluster import cluster_items
from ..analysis.sentiment import lexicon_score
from ..models import Item
from ..report.weekly import matches_keyword

#: Window choices offered by the scope bar: key -> days.
WINDOWS = {"24h": 1, "7d": 7, "30d": 30}
DEFAULT_WINDOW = "7d"

#: Verdict thresholds (Zone 7 prints this table verbatim).
MIN_SAMPLE = 5  # mentions in window below this -> insufficient data
BASELINE_DAYS = 28  # daily baseline = mean of the (up to) 28 days before the window, from the first mention on
ALERT_RATIO, ALERT_NEG = 3.0, 0.30  # both must hold
ELEVATED_RATIO, ELEVATED_NEG = 2.0, 0.35  # either holds
WATCH_RATIO, WATCH_NEG = 1.5, 0.20  # either holds

#: Order is severity order; the template maps keys to words and colors.
VERDICTS = ("na", "calm", "watch", "elevated", "alert")

#: Freshness of a source's last successful store, in hours.
FRESH_HOURS, STALE_HOURS = 24, 24 * 7


def _aware(dt: datetime | None) -> datetime:
    """UTC-aware copy; an undated item sorts first (callers filter undated items out beforehand)."""
    if dt is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


_TAG_RE = re.compile(r"<[^>]+>")
_LINK_RE = re.compile(r"https?://\S+")


def excerpt(text: str, limit: int = 160) -> str:
    """Plain-text excerpt: tags stripped, entities decoded, whitespace folded."""
    plain = " ".join(html.unescape(_TAG_RE.sub(" ", text or "")).split())
    return plain if len(plain) <= limit else plain[: limit - 1].rstrip() + "\u2026"


def without_links(text: str) -> str:
    """Post text with its bare URLs taken out, for use as a heading.

    Social posts often end in the link they share ("The Exit Has a Clock
    On It https://..."); as a title the URL is noise, and the mention's
    own link is one click away. A post that is nothing but a link keeps it.
    """
    stripped = " ".join(_LINK_RE.sub(" ", text or "").split())
    return stripped or (text or "")


def display_title(item: Item, limit: int = 110) -> str:
    """Title, or the post text for title-less sources (Bluesky, Reddit)."""
    return excerpt(item.title, limit) if item.title.strip() else excerpt(item.text, limit)


def heading_title(item: Item, limit: int = 110) -> str:
    """display_title for on-screen headings: a title-less post's bare URLs dropped.

    API and CSV exports keep display_title, where the title is the only
    copy of the post text.
    """
    if item.title.strip():
        return excerpt(item.title, limit)
    return excerpt(without_links(item.text), limit)


def sentiment_of(item: Item) -> float:
    """Lexicon score with the headline counted twice (same weighting as
    analysis.sentiment.score_item_detailed's lexicon path)."""
    return lexicon_score(f"{item.title} {item.title} {item.text}").score


def sentiment_evidence(item: Item) -> list[tuple[str, int, bool]]:
    """The words behind sentiment_of(item), headline counted twice like the score."""
    from ..analysis.sentiment import lexicon_evidence

    return lexicon_evidence(f"{item.title} {item.title} {item.text}")


def polarity(score: float) -> str:
    """Single site-wide caliber: sign of the score (as analysis.cross)."""
    if score > 0:
        return "pos"
    if score < 0:
        return "neg"
    return "neu"


@dataclass
class Scored:
    item: Item
    score: float

    @property
    def polarity(self) -> str:
        return polarity(self.score)


def score_items(items: list[Item]) -> list[Scored]:
    return [Scored(i, sentiment_of(i)) for i in items]


def in_scope(items: list[Item], keyword: str) -> list[Item]:
    return [i for i in items if matches_keyword(i, keyword)] if keyword else list(items)


def _in_window(items: list[Item], start: datetime, end: datetime) -> list[Item]:
    return [
        i for i in items
        if i.published_at is not None and start <= _aware(i.published_at) < end
    ]


def daily_series(items: list[Item], days: int, now: datetime) -> list[tuple[str, int]]:
    """Zero-filled daily counts for the `days` days ending today (UTC)."""
    counts = Counter(_aware(i.published_at).date() for i in items if i.published_at)
    start = now.date() - timedelta(days=days - 1)
    return [
        ((start + timedelta(days=k)).isoformat(), counts.get(start + timedelta(days=k), 0))
        for k in range(days)
    ]


def daily_sentiment(
    scored: list[Scored], days: int, now: datetime
) -> list[tuple[str, float | None]]:
    """Daily mean score; None (not 0) for days without mentions."""
    by_day: dict = {}
    for s in scored:
        if s.item.published_at is not None:
            by_day.setdefault(_aware(s.item.published_at).date(), []).append(s.score)
    start = now.date() - timedelta(days=days - 1)
    out = []
    for k in range(days):
        day = start + timedelta(days=k)
        vals = by_day.get(day)
        out.append((day.isoformat(), sum(vals) / len(vals) if vals else None))
    return out


@dataclass
class Situation:
    keyword: str
    window: str
    days: int
    now: datetime
    current: list[Scored]
    previous_count: int
    ratio_count: int  # mentions in window from sources that have history
    new_sources: list[tuple[str, int]]  # (source, mentions) excluded from the ratio
    baseline_per_window: float | None
    verdict: str
    reasons: list[tuple[str, dict]]  # (message key, params)
    confidence: int
    confidence_parts: list[tuple[str, int, int]]  # (part key, got, max)
    sources_in_window: list[tuple[str, int]]
    total_in_store: int
    stories: list[dict] = field(default_factory=list)
    stories_from: tuple[int, int] | None = None  # (newest used, all in window) when STORY_LIMIT applied
    spikes: list[dict] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.current)

    @property
    def sentiment_split(self) -> dict[str, int]:
        split = Counter(s.polarity for s in self.current)
        return {k: split.get(k, 0) for k in ("pos", "neu", "neg")}

    @property
    def negative_share(self) -> float | None:
        return self.sentiment_split["neg"] / self.count if self.count else None

    @property
    def volume_ratio(self) -> float | None:
        if self.baseline_per_window is None or (self.ratio_count == 0 and self.new_sources):
            return None
        return self.ratio_count / max(self.baseline_per_window, 1.0)

    @property
    def change_vs_previous(self) -> float | None:
        """Fractional change vs the previous window; None when it was empty."""
        if not self.previous_count:
            return None
        return (self.count - self.previous_count) / self.previous_count


def _baseline(items: list[Item], window_start: datetime, days: int) -> float | None:
    """Mean daily count over the BASELINE_DAYS before the window, scaled to it.

    Mean, not median: monitoring history is sparse (most days hold zero
    mentions for a niche keyword), and a median of zeros would turn
    every single mention into an "infinite" spike.

    Only days since the first stored mention count: a day before it is
    not a quiet day, it is a day nobody was watching. Averaging those in
    as zeros would make every install's first four weeks look like a
    surge (three days of history read as 3/28 of the real daily rate).

    None when the store holds no full day older than the window - with
    no history there is no baseline, and the ratio must not be invented.
    """
    dated = [_aware(i.published_at) for i in items if i.published_at]
    if not dated or min(dated) >= window_start:
        return None
    first_day = min(dated).date()
    hist_start = window_start - timedelta(days=BASELINE_DAYS)
    counts = Counter(d.date() for d in dated if hist_start <= d < window_start)
    covered = [day for day in ((hist_start + timedelta(days=k)).date() for k in range(BASELINE_DAYS))
               if day >= first_day]
    if not covered:  # history starts the day the window does: less than a day to compare with
        return None
    return sum(counts.get(day, 0) for day in covered) / len(covered) * days


def decide(
    count: int, ratio: float | None, neg: float | None,
    new_sources: list[tuple[str, int]] | None = None,
) -> tuple[str, list[tuple[str, dict]]]:
    """Verdict + the reasons that fired. Thresholds: module constants."""
    if count < MIN_SAMPLE:
        return "na", [("r_small_sample", {"n": count, "min": MIN_SAMPLE})]
    r = ratio if ratio is not None else 0.0
    g = neg if neg is not None else 0.0
    reasons: list[tuple[str, dict]] = []
    if new_sources:
        reasons.append(("r_new_sources", {
            "names": ", ".join(n for n, _ in new_sources),
            "n": sum(c for _, c in new_sources),
        }))
    if ratio is None and not new_sources:
        reasons.append(("r_no_baseline", {}))
    if r >= ALERT_RATIO and g >= ALERT_NEG:
        reasons.append(("r_alert", {"ratio": r, "neg": g}))
        return "alert", reasons
    for level, r_th, g_th in (
        ("elevated", ELEVATED_RATIO, ELEVATED_NEG),
        ("watch", WATCH_RATIO, WATCH_NEG),
    ):
        fired = []
        if r >= r_th:
            fired.append(("r_ratio", {"ratio": r, "th": r_th}))
        if g >= g_th:
            fired.append(("r_neg", {"neg": g, "th": g_th}))
        if fired:
            return level, reasons + fired
    if ratio is None:  # nothing to compare the volume with: say so, never "0.0x baseline"
        reasons.append(("r_calm_neg", {"neg": g}))
    else:
        reasons.append(("r_calm", {"ratio": r, "neg": g}))
    return "calm", reasons


def evidence_quality(
    count: int, n_sources: int, comparable: float, latest: datetime | None, now: datetime
) -> tuple[int, list[tuple[str, int, int]]]:
    """0-100 evidence-quality score and its parts (part, got, max).

    `comparable` is the share of in-window mentions that come from
    sources with a baseline (0..1): a ratio built on a sliver of the
    sample is weak evidence however large the sample is.
    """
    sample = round(min(count / 50.0, 1.0) * 30)
    spread = round(min(n_sources / 3.0, 1.0) * 20)
    base = round(max(0.0, min(comparable, 1.0)) * 25)
    backend = 5  # lexicon baseline; an LLM-scored view would earn more
    if latest is None:
        fresh = 0
    else:
        age_h = (now - latest).total_seconds() / 3600
        fresh = 20 if age_h <= 6 else 12 if age_h <= 24 else 4
    parts = [
        ("q_sample", sample, 30),
        ("q_spread", spread, 20),
        ("q_baseline", base, 25),
        ("q_backend", backend, 5),
        ("q_fresh", fresh, 20),
    ]
    return sum(p[1] for p in parts), parts


#: Story clustering looks at the newest this-many mentions of a window. Its cost grows with the
#: square of the input (mentions sharing a name are all compared), and at 7,000 mentions the
#: 30-day window took minutes - past the demo function's 30 s limit (#49 follow-up). Verdicts,
#: counts and receipts still use every mention; only the story cards are drawn from this slice.
#: Clusters are memoised per exact set of mentions, so a refresh between collection rounds does
#: not pay for the same clustering twice.
STORY_LIMIT = 400


def _newest(scored: list[Scored], limit: int) -> list[Scored]:
    if len(scored) <= limit:
        return scored
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    return sorted(scored, key=lambda s: _aware(s.item.published_at) if s.item.published_at else oldest,
                  reverse=True)[:limit]


_STORY_CACHE: dict[tuple, list] = {}
_STORY_CACHE_MAX = 32


def _clusters_cached(items: list[Item]) -> list:
    """cluster_items() memoised on the exact set of mentions: a page refresh
    between two collection rounds sees the same mentions, so it must not pay
    for the same clustering twice. Cached clusters hold Item objects from the
    first call; callers key by item_key, never by object identity."""
    key = (tuple(sorted(f"{i.source}:{i.external_id}" for i in items)),)
    hit = _STORY_CACHE.get(key)
    if hit is not None:
        return hit
    clusters = cluster_items(items)
    if len(_STORY_CACHE) >= _STORY_CACHE_MAX:
        _STORY_CACHE.pop(next(iter(_STORY_CACHE)))
    _STORY_CACHE[key] = clusters
    return clusters


def _story_cards(scored: list[Scored], days: int, now: datetime, limit: int = 6) -> list[dict]:
    """Multi-mention story clusters among the window's newest STORY_LIMIT mentions, ranked by size."""
    scored = _newest(scored, STORY_LIMIT)
    by_key = {f"{s.item.source}:{s.item.external_id}": s.score for s in scored}
    cards = []
    for c in _clusters_cached([s.item for s in scored]):
        if c.size < 2:
            continue
        scores = [by_key.get(f"{i.source}:{i.external_id}", 0.0) for i in c.items]
        first = min(c.items, key=lambda i: _aware(i.published_at) if i.published_at else now)
        cards.append({
            "label": excerpt(without_links(c.label), 110) or display_title(c.items[0]),
            "size": c.size,
            "sources": c.sources,
            "neg_share": sum(1 for v in scores if v < 0) / len(scores),
            "mean": sum(scores) / len(scores),
            "first_source": first.source,
            "first_url": first.url,
            "span_hours": c.span_hours,
            "spark": [n for _, n in daily_series(c.items, min(days, 14), now)],
            "titles": [i.title for i in c.items[:3]],
        })
        if len(cards) == limit:
            break
    return cards


def situation(
    items: list[Item], keyword: str = "", window: str = DEFAULT_WINDOW,
    now: datetime | None = None, with_stories: bool = True,
) -> Situation:
    now = now or datetime.now(timezone.utc)
    if window not in WINDOWS:
        window = DEFAULT_WINDOW
    days = WINDOWS[window]
    scoped = in_scope(items, keyword)
    start = now - timedelta(days=days)
    current = score_items(_in_window(scoped, start, now + timedelta(minutes=1)))
    previous = _in_window(scoped, start - timedelta(days=days), start)
    # Volume ratio runs on "mature" sources only: a source whose first
    # stored mention falls inside the window has no history, and its
    # whole backlog would read as a spike the day it is switched on.
    first_seen: dict[str, datetime] = {}
    for i in scoped:
        if i.published_at is not None:
            d = _aware(i.published_at)
            if i.source not in first_seen or d < first_seen[i.source]:
                first_seen[i.source] = d
    # Each source's baseline counts from that source's own first mention: a
    # source added later must not average its unwatched days in as zeros. A
    # source with less than a day of history before the window has no
    # baseline yet and is reported as new rather than compared.
    by_source: dict[str, list[Item]] = {}
    for i in scoped:
        by_source.setdefault(i.source, []).append(i)
    per_source: dict[str, float] = {}
    for source, d in first_seen.items():
        if d < start:
            b = _baseline(by_source[source], start, days)
            if b is not None:
                per_source[source] = b
    mature = set(per_source)
    baseline = sum(per_source.values()) if per_source else None
    ratio_count = sum(1 for s in current if s.item.source in mature)
    new_sources = Counter(
        s.item.source for s in current if s.item.source not in mature
    ).most_common()
    neg = (sum(1 for s in current if s.score < 0) / len(current)) if current else None
    ratio = (ratio_count / max(baseline, 1.0)) if baseline is not None else None
    if ratio_count == 0 and new_sources:
        ratio = None  # nothing comparable in the window: unknown, not "0x"
    verdict, reasons = decide(len(current), ratio, neg, new_sources)
    src = Counter(s.item.source for s in current).most_common()
    latest = max((_aware(s.item.published_at) for s in current), default=None)
    comparable = ratio_count / len(current) if (current and baseline is not None) else 0.0
    conf, parts = evidence_quality(len(current), len(src), comparable, latest, now)
    sit = Situation(
        keyword=keyword, window=window, days=days, now=now, current=current,
        previous_count=len(previous), ratio_count=ratio_count, new_sources=new_sources,
        baseline_per_window=baseline, verdict=verdict,
        reasons=reasons, confidence=conf, confidence_parts=parts,
        sources_in_window=src, total_in_store=len(items),
    )
    if with_stories:
        sit.stories = _story_cards(current, days, now)
        if len(current) > STORY_LIMIT:
            sit.stories_from = (STORY_LIMIT, len(current))
    return sit


def source_health(stats: list[dict], window_counts: dict[str, int], now: datetime) -> list[dict]:
    """Per-source liveness rows for Zone 6 (from Store.source_stats())."""
    rows = []
    for s in stats:
        last = s["last_fetched_at"]
        age_h = (now - _aware(last)).total_seconds() / 3600 if last else None
        if age_h is None:
            status = "plan"
        elif age_h <= FRESH_HOURS:
            status = "ok"
        elif age_h <= STALE_HOURS:
            status = "wip"
        else:
            status = "plan"
        rows.append({**s, "age_hours": age_h, "status": status,
                     "in_window": window_counts.get(s["source"], 0)})
    return rows


def source_sentiment_rows(sit: Situation) -> list[dict]:
    """Source x sentiment cross table for Zone 5."""
    by_src: dict[str, list[float]] = {}
    for s in sit.current:
        by_src.setdefault(s.item.source, []).append(s.score)
    rows = []
    for src, n in sit.sources_in_window:
        vals = by_src[src]
        rows.append({
            "source": src, "count": n, "share": n / sit.count if sit.count else 0.0,
            "pos": sum(1 for v in vals if v > 0), "neu": sum(1 for v in vals if v == 0),
            "neg": sum(1 for v in vals if v < 0), "mean": sum(vals) / len(vals),
        })
    return rows


#: Bumped whenever a threshold or formula above changes: receipts made
#: under a different caliber version are not comparable.
CALIBER_VERSION = "2026-10-24.1"


def receipt(sit: Situation) -> dict:
    """Verdict receipt: a digest of exactly what the verdict was computed from.

    Same mentions + same window + same thresholds -> same digest, on any
    machine. An operator (or an auditor, or an agent) can re-run the
    computation and prove the verdict was not edited after the fact.
    """
    keys = sorted(f"{s.item.source}:{s.item.external_id}" for s in sit.current)
    window_end = sit.now.replace(second=0, microsecond=0)
    basis = {
        "caliber": CALIBER_VERSION,
        "scope": sit.keyword,
        "window": sit.window,
        "window_end": window_end.isoformat(),
        "thresholds": [MIN_SAMPLE, BASELINE_DAYS, ALERT_RATIO, ALERT_NEG,
                       ELEVATED_RATIO, ELEVATED_NEG, WATCH_RATIO, WATCH_NEG],
        "mentions": keys,
        "verdict": sit.verdict,
    }
    digest = hashlib.sha256(json.dumps(basis, sort_keys=True).encode("utf-8")).hexdigest()
    return {"digest": digest, "short": digest[:12], "caliber": CALIBER_VERSION,
            "window_end": basis["window_end"], "n": len(keys)}


def distance_to_next(sit: Situation) -> dict | None:
    """What it would take to move the verdict one level up.

    Two independent routes - more volume (from sources with history) or
    more negative mentions - each as an exact mention count. None when
    already at 'alert' or when the sample is too small to judge.
    """
    order = {"calm": ("watch", WATCH_RATIO, WATCH_NEG),
             "watch": ("elevated", ELEVATED_RATIO, ELEVATED_NEG)}
    if sit.verdict == "elevated":
        # alert needs ratio AND negativity together: report both gaps.
        nxt, r_th, g_th = "alert", ALERT_RATIO, ALERT_NEG
    elif sit.verdict in order:
        nxt, r_th, g_th = order[sit.verdict]
    else:
        return None
    vol_gap = None
    if sit.baseline_per_window is not None:
        vol_gap = max(0, math.ceil(r_th * max(sit.baseline_per_window, 1.0) - 1e-9) - sit.ratio_count)
    neg = sit.sentiment_split["neg"]
    neg_gap = max(0, math.ceil((g_th * sit.count - neg) / (1 - g_th) - 1e-9))
    return {"next": nxt, "volume_gap": vol_gap, "negative_gap": neg_gap,
            "both_required": nxt == "alert"}
