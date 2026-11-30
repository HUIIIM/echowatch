"""Server-side SVG charts (D1).

The yuqing stack renders charts with ECharts in the browser. EchoWatch
takes the lightweight-equivalent route the UI spec mandates (docs/
ui-teardown-and-spec-2026-10-13.md, component notes): charts are
rendered as inline SVG on the server, with zero JavaScript and zero
dependencies, so the exact same chart renders identically in the
dashboard, in a saved brief file, and in an offline archive. Pure
stdlib; every function takes plain data sequences and returns one
self-contained SVG string.

Palette is the vertciti DNA (HUIIIM/.github design/tokens.json), not
invented here: ink #000000 carries the data (bars, lines, positive
points), bad #C62828 marks negative sentiment, orange #FF4713 is the
annotation pointer only, fg-3 #6B6B6B for axes/labels, line #DEDEDE for
grid. No green: green is reserved for ok-status chips, never a series.
"""

from __future__ import annotations

import html
import re

BRAND = "#000000"
BAR = "#000000"
NEGATIVE = "#C62828"
POINTER = "#FF4713"
NEUTRAL = "#6B6B6B"
INK = "#000000"
MUTED = "#6B6B6B"
HAIRLINE = "#DEDEDE"

#: Palettes by theme. "light" is the brief/print palette above. "site"
#: is the dashboard palette: CSS custom properties defined in
#: echowatch/web/static/ew.css (vertciti.com design DNA), so one SVG
#: follows the page into dark mode without a second render.
THEMES = {
    "light": {
        "brand": BRAND, "bar": BAR, "negative": NEGATIVE, "mark": POINTER,
        "neutral": NEUTRAL, "ink": INK, "muted": MUTED, "hairline": HAIRLINE,
    },
    "site": {
        "brand": "var(--fg)", "bar": "var(--fg)", "negative": "var(--bad)",
        "mark": "var(--orange)",
        "neutral": "var(--fg-3)", "ink": "var(--fg)", "muted": "var(--fg-3)",
        "hairline": "var(--line)",
    },
}

_VAR_PAINT = re.compile(r'(fill|stroke)="(var\([^"]+\))"')


def _finish(svg: str) -> str:
    """Move var() paints into style: presentation attributes can't take var()."""
    return _VAR_PAINT.sub(r'style="\1:\2"', svg)


_FONT = "'Nunito Sans', -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif"


def _open(width: int, height: int, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}" role="img" '
        f'font-family="{_FONT}"><title>{html.escape(title)}</title>'
    )


def _empty(
    width: int, height: int, title: str, message: str, theme: str = "light"
) -> str:
    muted = THEMES[theme]["muted"]
    return _finish(
        _open(width, height, title)
        + f'<text x="{width / 2:.0f}" y="{height / 2:.0f}" font-size="12" '
        f'fill="{muted}" text-anchor="middle">{html.escape(message)}</text>'
        + "</svg>"
    )


def _short_date(iso: str) -> str:
    """'2026-10-13' -> '10-13' for axis labels."""
    return iso[5:] if len(iso) >= 10 else iso


def daily_bars(
    series: list[tuple[str, int]],
    width: int = 720,
    height: int = 200,
    theme: str = "light",
    marks: dict[str, int] | None = None,
) -> str:
    """Vertical bar chart of daily mention counts, value-labelled.

    `marks` maps ISO dates to annotation numbers (timeline annotations,
    G6): each marked day gets a numbered flag above its bar; the page
    lists the numbered labels under the chart.

    `series` is [(iso date, count), ...] oldest first, zero-filled by
    the caller. Every bar carries its count above it; date labels are
    thinned when the series is long.
    """
    title = "Daily mentions"
    if not series:
        return _empty(width, height, title, "No data in period", theme)
    pal = THEMES[theme]
    top, bottom, left, right = (40 if marks else 22), 24, 10, 10
    plot_h = height - top - bottom
    plot_w = width - left - right
    n = len(series)
    max_v = max(c for _, c in series) or 1
    slot = plot_w / n
    bar_w = max(2.0, slot * 0.68)
    label_every = 1 if n <= 14 else max(1, n // 8)
    parts = [_open(width, height, title)]
    base_y = top + plot_h
    parts.append(
        f'<line x1="{left}" y1="{base_y}" x2="{left + plot_w}" '
        f'y2="{base_y}" stroke="{pal["hairline"]}" stroke-width="1"/>'
    )
    for i, (day, count) in enumerate(series):
        h = count / max_v * plot_h
        x = left + i * slot + (slot - bar_w) / 2
        y = base_y - h
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" '
            f'height="{h:.1f}" fill="{pal["bar"]}"/>'
        )
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{y - 4:.1f}" font-size="10" '
            f'fill="{pal["ink"]}" text-anchor="middle">{count}</text>'
        )
        if marks and day in marks:
            cx = x + bar_w / 2
            parts.append(
                f'<line x1="{cx:.1f}" y1="{top - 7}" x2="{cx:.1f}" y2="{top - 1}" '
                f'stroke="{pal["mark"]}" stroke-width="2"/>'
                f'<rect x="{cx - 7:.1f}" y="{top - 20}" width="14" height="13" '
                f'fill="{pal["mark"]}"/>'
                f'<text x="{cx:.1f}" y="{top - 10}" font-size="9" font-weight="700" '
                f'fill="#000" text-anchor="middle">{marks[day]}</text>'
            )
        if i % label_every == 0 or i == n - 1:
            parts.append(
                f'<text x="{x + bar_w / 2:.1f}" y="{base_y + 14}" '
                f'font-size="9" fill="{pal["muted"]}" text-anchor="middle">'
                f"{html.escape(_short_date(day))}</text>"
            )
    parts.append("</svg>")
    return _finish("".join(parts))


def sentiment_line(
    series: list[tuple[str, float | None]],
    width: int = 720,
    height: int = 200,
    theme: str = "light",
) -> str:
    """Line chart of daily mean sentiment over the fixed [-1, +1] domain.

    Days whose value is None (no mentions that day, hence no score)
    BREAK the line: each maximal run of scored days becomes its own
    path, and no segment ever bridges a gap - an interpolated line
    would invent sentiment for days that have none. Scored points are
    always drawn as dots: ink for >= 0, bad red for < 0
    (the DNA negative marker), so even a one-day run is visible.
    """
    title = "Daily mean sentiment"
    scored = [(d, v) for d, v in series if v is not None]
    if not scored:
        return _empty(width, height, title, "No sentiment data in period", theme)
    pal = THEMES[theme]
    top, bottom, left, right = 14, 24, 34, 10
    plot_h = height - top - bottom
    plot_w = width - left - right
    n = len(series)

    def x_at(i: int) -> float:
        if n == 1:
            return left + plot_w / 2
        return left + i * (plot_w / (n - 1))

    def y_at(v: float) -> float:
        return top + (1.0 - (v + 1.0) / 2.0) * plot_h

    parts = [_open(width, height, title)]
    for gv, label in ((-1.0, "-1"), (0.0, "0"), (1.0, "+1")):
        gy = y_at(gv)
        stroke = pal["neutral"] if gv == 0.0 else pal["hairline"]
        parts.append(
            f'<line x1="{left}" y1="{gy:.1f}" x2="{left + plot_w}" '
            f'y2="{gy:.1f}" stroke="{stroke}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{left - 4}" y="{gy + 3:.1f}" font-size="9" '
            f'fill="{pal["muted"]}" text-anchor="end">{label}</text>'
        )
    # Paths: one per maximal run of >= 2 consecutive scored days.
    run: list[tuple[float, float]] = []

    def flush() -> None:
        if len(run) >= 2:
            d = f"M {run[0][0]:.1f} {run[0][1]:.1f} " + " ".join(
                f"L {x:.1f} {y:.1f}" for x, y in run[1:]
            )
            parts.append(
                f'<path d="{d}" fill="none" stroke="{pal["brand"]}" '
                f'stroke-width="2"/>'
            )
        run.clear()

    for i, (_day, v) in enumerate(series):
        if v is None:
            flush()
        else:
            run.append((x_at(i), y_at(v)))
    flush()
    # Dots for every scored point (also the only mark for 1-day runs).
    for i, (_day, v) in enumerate(series):
        if v is None:
            continue
        color = pal["brand"] if v >= 0 else pal["negative"]
        parts.append(
            f'<circle cx="{x_at(i):.1f}" cy="{y_at(v):.1f}" r="3" '
            f'fill="{color}"/>'
        )
    if series:
        for i in (0, n - 1):
            parts.append(
                f'<text x="{x_at(i):.1f}" y="{top + plot_h + 14}" '
                f'font-size="9" fill="{pal["muted"]}" text-anchor="middle">'
                f"{html.escape(_short_date(series[i][0]))}</text>"
            )
    parts.append("</svg>")
    return _finish("".join(parts))


def source_bars(
    sources: list[tuple[str, int]],
    width: int = 720,
    row_h: int = 22,
    theme: str = "light",
) -> str:
    """Horizontal bar chart of mention counts per source, count-labelled."""
    title = "Mentions by source"
    if not sources:
        return _empty(width, 48, title, "No data in period", theme)
    pal = THEMES[theme]
    label_w, count_w, pad = 120, 46, 6
    height = pad * 2 + row_h * len(sources)
    bar_x0 = label_w
    bar_x1 = width - count_w
    max_v = max(c for _, c in sources) or 1
    parts = [_open(width, height, title)]
    for idx, (name, count) in enumerate(sources):
        cy = pad + idx * row_h + row_h / 2
        bar_len = count / max_v * (bar_x1 - bar_x0)
        label = name if len(name) <= 18 else name[:17] + "\u2026"
        parts.append(
            f'<text x="{label_w - 6}" y="{cy + 4:.1f}" font-size="11" '
            f'fill="{pal["ink"]}" text-anchor="end">{html.escape(label)}</text>'
        )
        parts.append(
            f'<rect x="{bar_x0}" y="{cy - 6:.1f}" '
            f'width="{bar_len:.1f}" height="12" fill="{pal["brand"]}"/>'
        )
        parts.append(
            f'<text x="{bar_x0 + bar_len + 5:.1f}" y="{cy + 4:.1f}" '
            f'font-size="11" fill="{pal["muted"]}">{count}</text>'
        )
    parts.append("</svg>")
    return _finish("".join(parts))


def sparkline(
    values: list[int], width: int = 96, height: int = 26, theme: str = "light",
    color: str | None = None,
) -> str:
    """Tiny trend line for list rows (event cards). No axes, no labels.

    A flat all-zero series still renders (a baseline), so a row never
    shows a hole where its trend should be.
    """
    pal = THEMES[theme]
    stroke = color or pal["neutral"]
    if not values:
        return _empty(width, height, "Trend", "", theme)
    n = len(values)
    max_v = max(values) or 1
    pad = 3

    def x_at(i: int) -> float:
        return pad if n == 1 else pad + i * (width - 2 * pad) / (n - 1)

    def y_at(v: int) -> float:
        return height - pad - v / max_v * (height - 2 * pad)

    d = "M " + " L ".join(f"{x_at(i):.1f} {y_at(v):.1f}" for i, v in enumerate(values))
    return _finish(
        _open(width, height, "Trend")
        + f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="1.6" '
        'stroke-linejoin="round" stroke-linecap="round"/>'
        + f'<circle cx="{x_at(n - 1):.1f}" cy="{y_at(values[-1]):.1f}" r="2.2" '
        f'fill="{stroke}"/></svg>'
    )
