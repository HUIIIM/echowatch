"""Mention-volume spike detection.

Caliber - shared with report.weekly.compute_hot_events (which backs
the MCP `hot_events` tool and the periodic brief), so every surface
agrees on what counts as a spike:

- Series are per calendar day (UTC), zero-filled across the span from
  the first to the last day present.
- A day's baseline is the *median* of all other days' counts in the
  span, floored at 1.0 for the ratio so a lone busy day reports
  ratio == its count instead of infinity.
- A day is a spike when it has >= MIN_SPIKE_COUNT mentions and its
  ratio vs baseline is >= MIN_SPIKE_RATIO.

This module only *detects*: it turns counts into Spike signals.
alerts.py owns rules and webhook delivery (see
alerts.observations_from_spikes for the adapter).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median

from ..models import Item

#: A day needs at least this many mentions to count as a spike
#: (same threshold as report.weekly.compute_hot_events).
MIN_SPIKE_COUNT = 2

#: ... and a count/baseline ratio of at least this.
MIN_SPIKE_RATIO = 1.5


@dataclass
class Spike:
    keyword: str
    date: str  # ISO date
    count: int
    baseline: float
    ratio: float  # count / baseline


def _parse_day(text: str):
    return datetime.strptime(text, "%Y-%m-%d").date()


def detect_spikes(daily_counts: dict[str, list[tuple[str, int]]]) -> list[Spike]:
    """Detect spike days in per-keyword daily count series.

    daily_counts: keyword -> [(ISO date, count), ...]. Days missing
    from a series are treated as zero within the series' own span
    (first to last date present), matching compute_hot_events.
    Results are sorted by ratio, then count, descending.
    """
    spikes: list[Spike] = []
    for keyword, series in daily_counts.items():
        if not series:
            continue
        by_day = {day: count for day, count in series}
        first, last = _parse_day(min(by_day)), _parse_day(max(by_day))
        span_days = (last - first).days + 1
        days = [first + timedelta(days=k) for k in range(span_days)]
        counts = [by_day.get(day.isoformat(), 0) for day in days]
        for idx, day in enumerate(days):
            count = counts[idx]
            if count < MIN_SPIKE_COUNT:
                continue
            others = counts[:idx] + counts[idx + 1 :]
            baseline = float(median(others)) if others else 0.0
            ratio = count / max(baseline, 1.0)
            if ratio < MIN_SPIKE_RATIO:
                continue
            spikes.append(
                Spike(
                    keyword=keyword,
                    date=day.isoformat(),
                    count=count,
                    baseline=baseline,
                    ratio=round(ratio, 2),
                )
            )
    spikes.sort(key=lambda s: (s.ratio, s.count), reverse=True)
    return spikes


def counts_by_day(items: list[Item]) -> list[tuple[str, int]]:
    """Zero-filled (ISO date, count) series over a set of items.

    Items without a publish time are skipped. Days run from the first
    to the last item's UTC calendar day, oldest first.
    """
    by_day: dict[str, int] = {}
    for item in items:
        if item.published_at is None:
            continue
        pub = item.published_at
        if pub.tzinfo is None:
            pub = pub.replace(tzinfo=timezone.utc)
        key = pub.astimezone(timezone.utc).date().isoformat()
        by_day[key] = by_day.get(key, 0) + 1
    if not by_day:
        return []
    first, last = _parse_day(min(by_day)), _parse_day(max(by_day))
    series: list[tuple[str, int]] = []
    day = first
    while day <= last:
        series.append((day.isoformat(), by_day.get(day.isoformat(), 0)))
        day += timedelta(days=1)
    return series


def spikes_from_items(items: list[Item], keyword: str) -> list[Spike]:
    """Spikes in one already keyword-filtered item set.

    The caller owns keyword matching (report.weekly.matches_keyword
    semantics); this just labels the resulting spikes with `keyword`.
    """
    return detect_spikes({keyword: counts_by_day(items)})
