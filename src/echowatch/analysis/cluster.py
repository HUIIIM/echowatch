"""Story clustering (A5).

Groups items into story clusters so a spike can be explained as "one
story, N mentions" instead of raw counts. Two items join the same
cluster when any of these hold:

- **same link**: identical canonical URL (dedupe.canonical_url);
- **similar text**: layer-2 similarity (dedupe.text_similarity) of
  title or of title+body at/above the threshold;
- **shared entity**: both titles name the same multi-word capitalized
  entity ("Cerebras CEO", "Federal Reserve") and their title tokens
  still overlap meaningfully - the cross-source rewrite case, where
  wording differs but the subject is unmistakably the same.

Merging is union-find over pairwise edges, so membership is
transitive. The cluster label is the medoid item's title: the member
most similar to all the others. Pure stdlib. Pairs are not all compared:
prefix filtering over rare-first token order (Bayardo et al., 2007) yields
every pair that *can* reach a similarity threshold, plus pairs sharing a
URL or an entity, and only those are scored - the same clusters as the
O(n^2) scan, at a fraction of the cost.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

from ..dedupe import canonical_url, normalize_text, profile_similarity, sim_profile
from ..models import Item

_ENTITY_RE = re.compile(r"(?:[A-Z][\w&.'-]*(?:\s+(?:of|the|de|&)\s+|\s+)){1,}[A-Z][\w&.'-]*")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _title_entities(title: str) -> set[str]:
    """Multi-word capitalized phrases in a title, lowercased.

    "Cerebras CEO says ..." -> {"cerebras ceo"}. Single words are too
    ambiguous to merge on; phrases are the entity signal.
    """
    entities = set()
    for m in _ENTITY_RE.finditer(title or ""):
        # A capitalized phrase immediately followed by ':' is a rubric
        # prefix ("Launch HN: ..."), not an entity.
        if title[m.end() : m.end() + 1] == ":":
            continue
        phrase = " ".join(m.group(0).lower().split())
        if len(phrase.split()) >= 2:
            entities.add(phrase)
    return entities


@dataclass
class Cluster:
    label: str
    items: list[Item]

    @property
    def size(self) -> int:
        return len(self.items)

    @property
    def sources(self) -> dict[str, int]:
        """Member count per source, e.g. {"hn": 3, "gdelt": 2}."""
        return dict(Counter(i.source for i in self.items))

    @property
    def start(self) -> datetime | None:
        dated = [_aware(i.published_at) for i in self.items if i.published_at]
        return min(dated) if dated else None

    @property
    def end(self) -> datetime | None:
        dated = [_aware(i.published_at) for i in self.items if i.published_at]
        return max(dated) if dated else None

    @property
    def span_hours(self) -> float | None:
        """Hours between the first and last member; None if undated."""
        if self.start is None or self.end is None:
            return None
        return (self.end - self.start).total_seconds() / 3600.0


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


@dataclass
class _Features:
    """Everything _linked compares, computed once per item instead of once per pair."""

    url: str
    title: tuple[frozenset, frozenset]
    full: tuple[frozenset, frozenset]
    entities: set[str]
    title_tokens: set[str]

    @classmethod
    def of(cls, item: Item) -> _Features:
        return cls(
            # URL merging requires real URLs on both sides: canonical_url("")
            # is the same placeholder for every URL-less item and must never
            # merge them.
            url=canonical_url(item.url) if item.url else "",
            title=sim_profile(item.title),
            full=sim_profile((item.title or "") + " " + (item.text or "")),
            entities=_title_entities(item.title),
            title_tokens=set(_TOKEN_RE.findall(normalize_text(item.title))),
        )


def _linked(a: _Features, b: _Features, threshold: float) -> bool:
    if a.url and a.url == b.url:
        return True
    if profile_similarity(a.title, b.title) >= threshold:
        return True
    if profile_similarity(a.full, b.full) >= threshold + 0.15:
        return True
    if a.entities & b.entities and a.title_tokens and b.title_tokens:
        union = a.title_tokens | b.title_tokens
        return len(a.title_tokens & b.title_tokens) / len(union) >= 0.25
    return False


def _medoid_label(members: list[Item]) -> str:
    """Title of the member most similar to the rest of the cluster."""
    if len(members) == 1:
        return members[0].title
    best_title, best_score = members[0].title, -1.0
    profiles = [sim_profile(m.title) for m in members]
    for k, cand in enumerate(members):
        total = sum(profile_similarity(profiles[k], p) for j, p in enumerate(profiles) if j != k)
        if total > best_score:
            best_title, best_score = cand.title, total
    return best_title


def _prefix_pairs(sets: list[frozenset], tau: float, rank: dict[str, int]) -> set[tuple[int, int]]:
    """Every (i, j) whose token-set Jaccard can be >= tau.

    Jaccard >= tau forces a shared token among the first |x| - ceil(tau*|x|) + 1
    tokens of each set under any fixed global order; rare-first keeps those
    prefixes selective.
    """
    index: dict[str, list[int]] = defaultdict(list)
    pairs: set[tuple[int, int]] = set()
    for i, tokens in enumerate(sets):
        if not tokens:
            continue
        ordered = sorted(tokens, key=lambda t: (rank[t], t))
        keep = len(ordered) - math.ceil(tau * len(ordered)) + 1
        for tok in ordered[:keep]:
            for j in index[tok]:
                pairs.add((j, i))
            index[tok].append(i)
    return pairs


def _group_pairs(keys: list, n: int) -> set[tuple[int, int]]:
    """All pairs of items that share a key (a URL, an entity)."""
    groups: dict[str, list[int]] = defaultdict(list)
    for i in range(n):
        for key in keys[i]:
            groups[key].append(i)
    return {(a, b) for members in groups.values() for x, a in enumerate(members) for b in members[x + 1:]}


def _candidate_pairs(feats: list[_Features], threshold: float) -> set[tuple[int, int]] | None:
    """Pairs that could link, or None when the threshold is too low to prune."""
    # similarity = 0.7 * token Jaccard + 0.3 * shingle Jaccard, shingle term <= 0.3
    tau_title = (threshold - 0.3) / 0.7 - 1e-9
    tau_full = (threshold + 0.15 - 0.3) / 0.7 - 1e-9
    if tau_title <= 0:
        return None
    freq = Counter(t for f in feats for t in f.full[0] | f.title[0])
    rank = {t: c for t, c in freq.items()}
    n = len(feats)
    pairs = _prefix_pairs([f.title[0] for f in feats], tau_title, rank)
    pairs |= _prefix_pairs([f.full[0] for f in feats], tau_full, rank)
    pairs |= _group_pairs([[f.url] if f.url else [] for f in feats], n)
    pairs |= _group_pairs([f.entities for f in feats], n)
    return pairs


def cluster_items(items: list[Item], threshold: float = 0.5) -> list[Cluster]:
    """Group items into story clusters, largest first.

    Ties break by earliest member date so the ordering is stable.
    Singletons are included: every item belongs to exactly one cluster.
    """
    n = len(items)
    uf = _UnionFind(n)
    feats = [_Features.of(item) for item in items]
    pairs = _candidate_pairs(feats, threshold)
    if pairs is None:
        pairs = {(i, j) for i in range(n) for j in range(i + 1, n)}
    for i, j in sorted(pairs):
        if _linked(feats[i], feats[j], threshold):
            uf.union(i, j)
    groups: dict[int, list[Item]] = {}
    for idx, item in enumerate(items):
        groups.setdefault(uf.find(idx), []).append(item)
    clusters = [
        Cluster(label=_medoid_label(members), items=members)
        for members in groups.values()
    ]
    clusters.sort(
        key=lambda c: (
            -c.size,
            c.start is None,
            c.start or datetime.min.replace(tzinfo=timezone.utc),
        )
    )
    return clusters
