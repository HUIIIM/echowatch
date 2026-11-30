"""Cross analysis (A8): the joins between sources, days, stories, words.

Single views say "how much" and "how positive"; cross analysis says
how the dimensions interact - which sources carry the sentiment,
which source-days drove the volume, how far one story spread across
sources, and which words travel together in headlines. Everything
here is an exact count or mean over the items handed in; nothing is
estimated. Pure stdlib.

`cross_analysis(items)` bundles the four cuts the brief renders.
Callers that already scored their items (the brief builder) may pass
`scores` aligned with `items` to avoid scoring twice - scoring is
the one step that can involve an LLM call.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import timezone
from itertools import combinations
from typing import Any

from ..models import Item
from .cluster import cluster_items
from .sentiment import score_item

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Function words and newsroom filler: they co-occur with everything
# and would drown the pairs that actually mean something.
_STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for",
    "with", "as", "at", "by", "from", "is", "are", "was", "were",
    "be", "been", "it", "its", "this", "that", "these", "those",
    "after", "before", "over", "under", "into", "out", "up", "down",
    "new", "says", "said", "say", "via", "amid", "will", "would",
    "can", "could", "has", "have", "had", "not", "no", "but", "if",
    "than", "then", "so", "such", "more", "most", "other", "about",
    "between", "through", "during", "per", "one", "two", "first",
}


def _day(item: Item) -> str | None:
    if item.published_at is None:
        return None
    pub = item.published_at
    if pub.tzinfo is None:
        pub = pub.replace(tzinfo=timezone.utc)
    return pub.astimezone(timezone.utc).date().isoformat()


def source_sentiment(
    items: list[Item], scores: list[float] | None = None
) -> list[dict]:
    """Per-source sentiment: count, mean score, pos/neu/neg split.

    Sorted by mention count desc, then source name. Classification
    uses the raw score sign: > 0 positive, < 0 negative, exactly
    0.0 neutral (lexicon scores land on 0.0 whenever no weighted
    word matched, which is a true neutral, not a missing value).
    """
    if scores is None:
        scores = [score_item(i) for i in items]
    agg: dict[str, dict] = {}
    for item, score in zip(items, scores, strict=True):  # caller contract: scores align with items
        row = agg.setdefault(
            item.source,
            {"source": item.source, "mentions": 0, "total": 0.0,
             "positive": 0, "neutral": 0, "negative": 0},
        )
        row["mentions"] += 1
        row["total"] += score
        if score > 0:
            row["positive"] += 1
        elif score < 0:
            row["negative"] += 1
        else:
            row["neutral"] += 1
    out = [
        {
            "source": r["source"],
            "mentions": r["mentions"],
            "mean": round(r["total"] / r["mentions"], 4),
            "positive": r["positive"],
            "neutral": r["neutral"],
            "negative": r["negative"],
        }
        for r in agg.values()
    ]
    out.sort(key=lambda r: (-r["mentions"], r["source"]))
    return out


def source_day_top(items: list[Item], limit: int = 10) -> list[dict]:
    """Busiest (source, day) combinations, count desc.

    Undated items cannot sit in a day cell and are skipped.
    """
    counts: Counter = Counter()
    for item in items:
        day = _day(item)
        if day is not None:
            counts[(item.source, day)] += 1
    ranked = sorted(
        counts.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1])
    )
    return [
        {"source": source, "date": day, "mentions": n}
        for (source, day), n in ranked[:limit]
    ]


def top_stories_spread(
    items: list[Item], limit: int = 10, min_size: int = 2
) -> list[dict]:
    """Top story clusters by cross-source spread.

    A story's spread is how many distinct sources carried it - the
    difference between "one outlet wrote it" and "it is everywhere".
    Sorted by source count desc, then cluster size desc. Singleton
    clusters are excluded: they have no spread to report.
    """
    out: list[dict[str, Any]] = []
    for cluster in cluster_items(items):
        if cluster.size < min_size:
            continue
        out.append(
            {
                "label": cluster.label,
                "mentions": cluster.size,
                "source_count": len(cluster.sources),
                "sources": cluster.sources,
                "start": cluster.start.isoformat() if cluster.start else None,
                "end": cluster.end.isoformat() if cluster.end else None,
            }
        )
    out.sort(key=lambda r: (-r["source_count"], -r["mentions"], r["label"]))
    return out[:limit]


def keyword_cooccurrence(items: list[Item], limit: int = 10) -> list[dict]:
    """Most frequent headline word pairs, counted per title.

    Title-level tokens (lowercase alphanumerics, stopwords and pure
    numbers removed, deduplicated within a title) - a pair counts
    once per title it appears in, so a repeated word cannot inflate
    its own pair. Sorted by title count desc, then pair.
    """
    counts: Counter = Counter()
    for item in items:
        tokens = {
            t
            for t in _TOKEN_RE.findall((item.title or "").lower())
            if t not in _STOPWORDS and any(ch.isalpha() for ch in t)
        }
        for pair in combinations(sorted(tokens), 2):
            counts[pair] += 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [
        {"pair": [a, b], "titles": n} for (a, b), n in ranked[:limit]
    ]


def cross_analysis(
    items: list[Item],
    scores: list[float] | None = None,
    limit: int = 10,
) -> dict:
    """Bundle the four cross cuts over one item set (e.g. a brief window)."""
    return {
        "source_sentiment": source_sentiment(items, scores=scores),
        "source_day_top": source_day_top(items, limit=limit),
        "top_stories": top_stories_spread(items, limit=limit),
        "keyword_pairs": keyword_cooccurrence(items, limit=limit),
    }
