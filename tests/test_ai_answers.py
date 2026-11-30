"""AI answer visibility tests: snapshots, idempotence, rank, honesty without a key.

The model is a stub (no network). Run with pytest, or directly:
python3 tests/test_ai_answers.py
"""

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch import ai_answers

NOW = datetime(2026, 10, 21, 12, 0, tzinfo=timezone.utc)


def _stub(question: str, system: str, model: str = "") -> str:
    if "recommend" in question:
        return "1. Globex - big\n2. Acme - reliable and great\n3. Initech - cheap"
    if "criticisms" in question:
        return "Acme has had outage problems and pricing complaints."
    return "Acme is a well known tooling company."


def test_snapshots_are_daily_and_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")
        assert ai_answers.ask(db, "Acme", now=NOW, chat=_stub)[:2] == (3, 0)
        assert ai_answers.ask(db, "Acme", now=NOW + timedelta(hours=3), chat=_stub)[:2] == (0, 0)
        assert ai_answers.ask(db, "Acme", now=NOW + timedelta(days=1), chat=_stub)[:2] == (3, 0)
        snaps = ai_answers.answers(db, "Acme")
        assert len(snaps) == 6 and ai_answers.scopes(db) == ["Acme"]
        alt = next(a for a in snaps if a.prompt_key == "alternatives")
        assert alt.rank_in_alternatives == 2 and alt.mentions_scope
        risks = next(a for a in snaps if a.prompt_key == "risks")
        assert risks.score < 0  # outage / problems / complaints are negative lexicon words


def test_failed_calls_store_nothing_and_no_key_asks_nothing():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")
        assert ai_answers.ask(db, "Acme", now=NOW, chat=lambda q, s, m: None)[:2] == (0, 3)
        saved = os.environ.pop("ECHOWATCH_LLM_API_KEY", None)
        try:
            assert ai_answers.ask(db, "Acme", now=NOW) == (0, 0, "")
        finally:
            if saved is not None:
                os.environ["ECHOWATCH_LLM_API_KEY"] = saved
        assert ai_answers.answers(db) == []


def test_multi_model_and_recommendation_share():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")

        def by_model(q, s, m):
            if "recommend" in q:
                return "1. Acme\n2. Globex" if m == "model-a" else "1. Globex\n2. Initech"
            return "fine"

        stored, failed, models = ai_answers.ask(db, "widgets", now=NOW, chat=by_model,
                                                models=["model-a", "model-b"])
        assert (stored, failed, models) == (6, 0, "model-a, model-b")
        share = ai_answers.recommendation_share(db, ["Acme", "Globex", "Initech", "Nobody"])
        assert share["answers"] == 2 and share["models"] == ["model-a", "model-b"]
        rows = {r["brand"]: r for r in share["rows"]}
        assert rows["Globex"]["share"] == 1.0 and rows["Globex"]["mean_rank"] == 1.5
        assert rows["Acme"]["share"] == 0.5 and rows["Acme"]["mean_rank"] == 1
        assert rows["Nobody"]["share"] == 0.0 and rows["Nobody"]["mean_rank"] is None
        assert share["rows"][0]["brand"] == "Globex"


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_ai_answers: {len(tests)}/{len(tests)} PASS")
