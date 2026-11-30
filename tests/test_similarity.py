"""Unit tests for the dedupe similarity layer (layer 2, A4).

Run directly:

    python3 tests/test_similarity.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.dedupe import find_similar, similarity, similarity_dedupe
from echowatch.models import Item


def make(title: str, text: str = "", ext: str = "1") -> Item:
    return Item(
        source="hn", external_id=ext, title=title,
        url=f"https://example.com/{ext}", text=text,
    )


def test_identical_scores_one():
    a = make("OpenAI launches new AI agent platform for developers")
    b = make("OpenAI launches new AI agent platform for developers", ext="2")
    assert similarity(a, b) == 1.0


def test_word_substitution_rewrite_is_similar():
    # Same story, one verb swapped: the classic cross-post rewrite.
    a = make("OpenAI launches new AI agent platform for developers")
    b = make("OpenAI unveils new AI agent platform for developers", ext="2")
    score = similarity(a, b)
    assert score >= 0.6, f"rewrite scored too low: {score}"
    hits = find_similar(a, [b])
    assert hits and hits[0][0] is b
    # ... and the dedupe layer drops it at the default threshold.
    assert len(similarity_dedupe([a, b])) == 1


def test_reordered_rewrite_is_similar():
    a = make("Company X raises $50M to expand its AI research lab")
    b = make("Company X expands AI research lab with $50M raise", ext="2")
    score = similarity(a, b)
    assert score >= 0.5, f"reordered rewrite scored too low: {score}"
    assert find_similar(a, [b])


def test_unrelated_is_not_similar():
    a = make("OpenAI launches new AI agent platform for developers")
    b = make("Local bakery wins regional sourdough competition", ext="2")
    assert similarity(a, b) < 0.2
    assert find_similar(a, [b]) == []
    assert len(similarity_dedupe([a, b])) == 2


def test_body_rewrite_needs_lower_threshold():
    # Full body rewrites score lower than headline rewrites; the
    # threshold knob exists for exactly this. Recorded honestly: at
    # the default 0.5 this pair is NOT merged, at 0.4 it is.
    a = make(
        "Startup ships AI agent",
        "The startup released an AI agent that automates customer "
        "support tickets for small businesses.",
    )
    b = make(
        "Startup releases AI agent",
        "A startup has released an AI agent to automate support "
        "tickets for small business customers.",
        ext="2",
    )
    score = similarity(a, b)
    assert 0.4 <= score < 0.5, f"unexpected body-rewrite score: {score}"
    assert find_similar(a, [b], threshold=0.4)


def test_find_similar_skips_exact_reposts():
    # Same normalized title + canonical URL = layer-1 hash territory;
    # find_similar must not report it as a "similar rewrite".
    a = make("Same headline here", ext="1")
    b = make("Same headline here", ext="1")
    assert find_similar(a, [b]) == []


if __name__ == "__main__":
    test_identical_scores_one()
    test_word_substitution_rewrite_is_similar()
    test_reordered_rewrite_is_similar()
    test_unrelated_is_not_similar()
    test_body_rewrite_needs_lower_threshold()
    test_find_similar_skips_exact_reposts()
    print("test_similarity: 6/6 PASS")
