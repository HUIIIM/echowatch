"""Tests for spike detection (echowatch.analysis.spike).

The caliber is shared with report.weekly.compute_hot_events: per-day
counts, zero-filled span, baseline = median of the *other* days,
ratio floored at a 1.0 baseline, spike at >= 2 mentions and
ratio >= 1.5.

Run with pytest, or directly (no pytest needed):

    python3 tests/test_spike.py
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.analysis.spike import counts_by_day, detect_spikes, spikes_from_items
from echowatch.models import Item


def test_single_spike_day_detected():
    series = [(f"2026-01-{d:02d}", 2) for d in range(1, 11)]
    series.append(("2026-01-11", 20))
    spikes = detect_spikes({"AI": series})
    assert len(spikes) == 1
    spike = spikes[0]
    assert spike.keyword == "AI"
    assert spike.date == "2026-01-11"
    assert spike.count == 20
    assert spike.baseline == 2.0
    assert spike.ratio == 10.0


def test_zero_filled_gap_days_count_toward_baseline():
    # Two busy days with a silent gap: the span zero-fills, so each
    # busy day's baseline is the median of [0, 0, 0, 3] = 0 -> floored.
    spikes = detect_spikes({"AI": [("2026-03-01", 3), ("2026-03-05", 3)]})
    assert [s.date for s in spikes] == ["2026-03-01", "2026-03-05"]
    assert all(s.ratio == 3.0 for s in spikes)


def test_uniform_volume_is_not_a_spike():
    series = [("2026-04-01", 5), ("2026-04-02", 5), ("2026-04-03", 5)]
    assert detect_spikes({"AI": series}) == []


def test_spikes_from_items():
    def item(ext_id: str, day: int, hour: int = 12) -> Item:
        return Item(
            source="hn",
            external_id=ext_id,
            title=f"post {ext_id}",
            url=f"https://example.com/{ext_id}",
            published_at=datetime(2026, 5, day, hour, tzinfo=timezone.utc),
        )

    items = [item("a", 1), item("b", 3)]
    items += [item(f"s{n}", 2) for n in range(6)]
    items.append(
        Item(source="hn", external_id="undated", title="no date", url="https://example.com/x")
    )
    series = counts_by_day(items)
    assert series == [("2026-05-01", 1), ("2026-05-02", 6), ("2026-05-03", 1)]
    spikes = spikes_from_items(items, "AI")
    assert len(spikes) == 1
    assert spikes[0].date == "2026-05-02" and spikes[0].count == 6
    assert spikes[0].ratio == 6.0


if __name__ == "__main__":
    test_single_spike_day_detected()
    test_zero_filled_gap_days_count_toward_baseline()
    test_uniform_volume_is_not_a_spike()
    test_spikes_from_items()
    print("test_spike: 4/4 PASS")
