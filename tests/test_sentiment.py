"""Unit tests for sentiment (A1) and the unified analysis entry (A2).

The environment is forced key-less so the lexicon/degraded paths are
what is exercised. Run directly:

    python3 tests/test_sentiment.py
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

os.environ.pop("ECHOWATCH_LLM_API_KEY", None)  # hermetic: no LLM here

from echowatch.analysis import llm as llm_layer
from echowatch.analysis import sentiment
from echowatch.models import Item

T0 = datetime(2026, 10, 13, 8, 0, tzinfo=timezone.utc)


def make(title: str, text: str = "", days: float = 0) -> Item:
    return Item(
        source="hn", external_id=title[:8], title=title,
        url="https://example.com/x", text=text,
        published_at=T0 + timedelta(days=days),
    )


def test_positive_text_scores_positive():
    r = sentiment.lexicon_score(
        "Excellent results: the brilliant new platform is a fantastic "
        "success with strong growth and happy users."
    )
    assert r.backend == "lexicon"
    assert r.score > 0.3, f"positive text scored {r.score}"


def test_negative_text_scores_negative():
    r = sentiment.lexicon_score(
        "Terrible failure: the awful update crashed systems, users are "
        "furious about the disastrous release and the losses."
    )
    assert r.score < -0.3, f"negative text scored {r.score}"


def test_neutral_text_scores_near_zero():
    r = sentiment.lexicon_score("The committee published the agenda.")
    assert abs(r.score) < 0.2, f"neutral text scored {r.score}"


def test_negation_flips():
    plain = sentiment.lexicon_score("The update is good")
    negated = sentiment.lexicon_score("The update is not good")
    assert plain.score > 0 > negated.score


def test_score_item_labels_backend():
    item = make("Great success for the brilliant team", "A fantastic win.")
    r = sentiment.score_item_detailed(item)
    assert r.backend == "lexicon"  # no key in this environment
    assert sentiment.backend_name() == "lexicon"
    assert sentiment.score_item(item) == r.score
    assert r.score > 0


def test_trend_groups_by_day():
    items = [
        make("Good growth and success", days=0),
        make("Terrible failure and losses", days=1),
        make("Another good win", days=1),
    ]
    series = sentiment.trend(items)
    assert [d for d, _ in series] == ["2026-10-13", "2026-10-14"]
    assert series[0][1] > 0 > series[1][1] or series[1][1] < series[0][1]
    assert all(-1.0 <= s <= 1.0 for _, s in series)


def test_analyze_degraded_path_is_labeled():
    item = make(
        "OpenAI launches new AI agent platform for developers",
        "The platform helps developers build agents quickly. "
        "It is a brilliant success, developers say.",
    )
    result = llm_layer.analyze(item, keyword="AI agent")
    assert result.degraded is True
    assert result.backend == "lexicon"
    assert result.sentiment > 0  # "brilliant success" in the body
    assert result.relevance == 1.0  # both keyword tokens present
    assert result.topics, "expected extracted topics"
    assert "openai" in result.topics or "platform" in result.topics
    assert result.summary.startswith("The platform helps developers")


def test_analyze_without_keyword_has_no_relevance():
    item = make("Local bakery wins regional sourdough competition",
                "A fantastic win for the small bakery.")
    result = llm_layer.analyze(item)
    assert result.degraded is True
    assert result.relevance is None


if __name__ == "__main__":
    test_positive_text_scores_positive()
    test_negative_text_scores_negative()
    test_neutral_text_scores_near_zero()
    test_negation_flips()
    test_score_item_labels_backend()
    test_trend_groups_by_day()
    test_analyze_degraded_path_is_labeled()
    test_analyze_without_keyword_has_no_relevance()
    print("test_sentiment: 8/8 PASS")
