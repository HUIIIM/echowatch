"""Unit tests for story clustering (A5).

Run directly:

    python3 tests/test_cluster.py
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.analysis.cluster import cluster_items
from echowatch.models import Item

T0 = datetime(2026, 10, 13, 8, 0, tzinfo=timezone.utc)


def make(title: str, url: str, source: str = "hn", ext: str = "1",
         hours: float = 0, text: str = "") -> Item:
    return Item(
        source=source, external_id=ext, title=title, url=url, text=text,
        published_at=T0 + timedelta(hours=hours),
    )


def _cluster_of(clusters, item):
    for c in clusters:
        if item in c.items:
            return c
    raise AssertionError("item not clustered")


def test_rewrite_pair_clusters_together():
    a = make("OpenAI launches new AI agent platform for developers",
             "https://example.com/a", ext="1")
    b = make("OpenAI unveils new AI agent platform for developers",
             "https://other.example.com/b", source="gdelt", ext="2")
    clusters = cluster_items([a, b])
    assert len(clusters) == 1
    assert clusters[0].size == 2


def test_shared_link_clusters_despite_different_titles():
    a = make("First framing of the story", "https://example.com/story",
             ext="1")
    b = make("Completely different headline words",
             "https://example.com/story?utm_source=rss", source="rss",
             ext="2")
    clusters = cluster_items([a, b])
    assert len(clusters) == 1 and clusters[0].size == 2


def test_shared_entity_clusters():
    # Wording differs a lot; the shared multi-word entity carries it.
    a = make("Cerebras CEO says AI chips are the future",
             "https://example.com/a", ext="1")
    b = make("Cerebras CEO unveils new AI chip roadmap",
             "https://other.example.com/b", source="techcrunch", ext="2")
    clusters = cluster_items([a, b])
    assert len(clusters) == 1 and clusters[0].size == 2


def test_unrelated_stays_singleton_and_fields():
    a = make("OpenAI launches new AI agent platform for developers",
             "https://example.com/a", ext="1", hours=0)
    b = make("OpenAI unveils new AI agent platform for developers",
             "https://other.example.com/b", source="gdelt", ext="2",
             hours=5)
    c = make("Local bakery wins regional sourdough competition",
             "https://example.com/c", source="rss", ext="3", hours=2)
    clusters = cluster_items([a, b, c])
    assert len(clusters) == 2
    big = clusters[0]  # largest first
    assert big.size == 2
    assert big.sources == {"hn": 1, "gdelt": 1}
    assert big.start == T0
    assert big.end == T0 + timedelta(hours=5)
    assert big.span_hours == 5.0
    assert big.label in (a.title, b.title)
    solo = _cluster_of(clusters, c)
    assert solo.size == 1 and solo.label == c.title


def test_empty_url_items_do_not_merge():
    # Regression (found on real data): URL-less items all canonicalize
    # to the same placeholder and must not collapse into one cluster.
    a = Item(source="bluesky", external_id="1", title="", url="")
    b = Item(source="bluesky", external_id="2", title="", url="")
    clusters = cluster_items([a, b])
    assert len(clusters) == 2


def test_rubric_prefix_is_not_an_entity():
    # Regression (found on real data): "Launch HN:" is a forum rubric,
    # not an entity - two different launches must stay separate.
    a = make("Launch HN: Skyvern (YC S23) - open-source AI agent for "
             "browser automations", "https://example.com/a", ext="1")
    b = make("Launch HN: Undermind (YC S24) - AI agent for discovering "
             "scientific papers", "https://example.com/b", ext="2")
    clusters = cluster_items([a, b])
    assert len(clusters) == 2


def test_empty_input():
    assert cluster_items([]) == []


if __name__ == "__main__":
    test_rewrite_pair_clusters_together()
    test_shared_link_clusters_despite_different_titles()
    test_shared_entity_clusters()
    test_unrelated_stays_singleton_and_fields()
    test_empty_url_items_do_not_merge()
    test_rubric_prefix_is_not_an_entity()
    test_empty_input()
    print("test_cluster: 7/7 PASS")
