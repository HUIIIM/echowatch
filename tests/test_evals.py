"""Evals stay honest: the recorded lexicon result is what the code produces today.

Changing the lexicon (or the polarity rule) without re-recording the eval fails here:
run `python evals/sentiment/run.py --record` and commit the new results file.
Run with pytest, or directly: python3 tests/test_evals.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals" / "sentiment"))

import run as sentiment_eval  # noqa: E402


def test_cases_are_well_formed():
    cases = sentiment_eval.load_cases()
    assert len(cases) == 70 and len({c["id"] for c in cases}) == 70
    assert {c["label"] for c in cases} == set(sentiment_eval.LABELS)
    per_category: dict[str, int] = {}
    for c in cases:
        per_category[c["category"]] = per_category.get(c["category"], 0) + 1
    assert set(per_category.values()) == {10}


def test_lexicon_result_matches_the_latest_recording():
    recorded = sorted((ROOT / "evals" / "sentiment" / "results").glob("*-lexicon.json"))
    assert recorded, "no recorded lexicon run"
    latest = json.loads(recorded[-1].read_text(encoding="utf-8"))
    now = sentiment_eval.evaluate(sentiment_eval.load_cases(), "lexicon")
    for key in ("cases", "accuracy", "macro_f1", "per_class", "by_category", "confusion"):
        assert now[key] == latest[key], f"{key} drifted from {recorded[-1].name}: re-run with --record"


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_evals: {len(tests)}/{len(tests)} PASS")
