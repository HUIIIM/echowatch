"""Tests for the SVG chart module (echowatch.charts).

Structural assertions on the generated SVG: element counts, gap
handling in the sentiment line, and empty-input behaviour. No
rendering engine needed - SVG is text.

Run with pytest, or directly (no pytest needed):

    python3 tests/test_charts.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch import charts


def test_daily_bars_structure():
    series = [("2026-10-09", 3), ("2026-10-10", 0), ("2026-10-11", 7),
              ("2026-10-12", 1), ("2026-10-13", 5)]
    svg = charts.daily_bars(series)
    assert svg.startswith("<svg"), "must be an SVG string"
    assert svg.count("<rect") == 5, "one rect per data point"
    assert ">7<" in svg, "peak value label present"
    assert "10-13" in svg, "short date axis label present"
    # all-zero input must not divide by zero or crash
    flat = charts.daily_bars([("2026-10-13", 0), ("2026-10-14", 0)])
    assert flat.count("<rect") == 2


def test_daily_bars_empty():
    svg = charts.daily_bars([])
    assert svg.startswith("<svg")
    assert "<rect" not in svg
    assert "No data" in svg


def test_sentiment_line_gap_breaks():
    series = [("2026-10-10", 0.5), ("2026-10-11", None),
              ("2026-10-12", -0.2), ("2026-10-13", 0.3),
              ("2026-10-14", None), ("2026-10-15", 0.9)]
    svg = charts.sentiment_line(series)
    assert svg.startswith("<svg")
    # 4 scored days -> 4 dots; the only run of >= 2 consecutive
    # scored days is (10-12, 10-13) -> exactly 1 path. A line that
    # bridged the None gaps would produce more/longer paths.
    assert svg.count("<circle") == 4, f"dots: {svg.count('<circle')}"
    assert svg.count("<path") == 1, f"paths: {svg.count('<path')}"
    # negative point uses the DNA bad-red colour
    assert charts.NEGATIVE in svg


def test_sentiment_line_edge_cases():
    # single scored day: dot visible, no path, no crash
    svg = charts.sentiment_line([("2026-10-13", -0.25)])
    assert svg.count("<circle") == 1
    assert svg.count("<path") == 0
    # all gaps: honest placeholder, no fabricated line
    svg = charts.sentiment_line([("2026-10-12", None), ("2026-10-13", None)])
    assert svg.count("<circle") == 0
    assert svg.count("<path") == 0
    assert "No sentiment data" in svg
    # empty input likewise
    assert "No sentiment data" in charts.sentiment_line([])


def test_source_bars_structure():
    svg = charts.source_bars([("gdelt", 75), ("hn", 50), ("rss", 7)])
    assert svg.startswith("<svg")
    assert svg.count("<rect") == 3
    assert "gdelt" in svg and ">75<" in svg
    empty = charts.source_bars([])
    assert empty.startswith("<svg") and "<rect" not in empty


if __name__ == "__main__":
    test_daily_bars_structure()
    test_daily_bars_empty()
    test_sentiment_line_gap_breaks()
    test_sentiment_line_edge_cases()
    test_source_bars_structure()
    print("test_charts: 5/5 PASS")
