"""Sentiment eval: how well does a backend label short brand mentions?

    python evals/sentiment/run.py                  # lexicon baseline (offline, deterministic)
    python evals/sentiment/run.py --backend llm    # the LLM backend (needs ECHOWATCH_LLM_API_KEY)
    python evals/sentiment/run.py --record         # also write results/<date>-<backend>.json

Cases (cases.jsonl): 70 short mentions in seven categories of ten - plain praise, plain
complaint, factual/neutral, negation, mixed, hard (sarcasm, slang, domain words) and Chinese.
They were written and labelled for this eval by the author; it is a regression check of known
behaviour classes, not an external benchmark, and too small for fine distinctions.

Labels map to scores the way the dashboard does (web.views.polarity): > 0 pos, < 0 neg, 0 neu.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from echowatch.analysis import sentiment  # noqa: E402
from echowatch.models import Item  # noqa: E402
from echowatch.web.views import polarity  # noqa: E402

LABELS = ("pos", "neu", "neg")


def load_cases(path: Path = HERE / "cases.jsonl") -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def predict(text: str, backend: str) -> tuple[str, float]:
    if backend == "lexicon":
        result = sentiment.lexicon_score(text)
    else:
        result = sentiment.score_item_detailed(Item(source="eval", external_id="eval", title=text, url=""))
        if result.backend != "llm":
            raise RuntimeError("the LLM backend did not answer (no key, or every call failed) - nothing recorded")
    return polarity(result.score), result.score


def evaluate(cases: list[dict], backend: str = "lexicon") -> dict:
    rows, confusion = [], Counter()
    for case in cases:
        label, score = predict(case["text"], backend)
        confusion[(case["label"], label)] += 1
        rows.append({**case, "predicted": label, "score": round(score, 4)})
    per_class = {}
    for lab in LABELS:
        tp = confusion[(lab, lab)]
        predicted = sum(confusion[(g, lab)] for g in LABELS)
        actual = sum(confusion[(lab, p)] for p in LABELS)
        precision = tp / predicted if predicted else 0.0
        recall = tp / actual if actual else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[lab] = {"precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3),
                          "support": actual}
    by_category: dict[str, list[bool]] = {}
    for r in rows:
        by_category.setdefault(r["category"], []).append(r["predicted"] == r["label"])
    correct = sum(r["predicted"] == r["label"] for r in rows)
    return {
        "backend": backend,
        "cases": len(rows),
        "accuracy": round(correct / len(rows), 3),
        "macro_f1": round(sum(c["f1"] for c in per_class.values()) / len(LABELS), 3),
        "per_class": per_class,
        "by_category": {k: round(sum(v) / len(v), 3) for k, v in by_category.items()},
        "confusion": {f"{g}->{p}": confusion[(g, p)] for g in LABELS for p in LABELS},
        "misses": [{k: r[k] for k in ("id", "category", "text", "label", "predicted", "score")}
                   for r in rows if r["predicted"] != r["label"]],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--backend", choices=("lexicon", "llm"), default="lexicon")
    ap.add_argument("--record", action="store_true", help="write results/<date>-<backend>.json")
    args = ap.parse_args(argv)
    report = evaluate(load_cases(), args.backend)
    report["run_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    print(f"{report['backend']}: accuracy {report['accuracy']:.1%}, macro-F1 {report['macro_f1']:.3f} "
          f"over {report['cases']} cases")
    for cat, acc in report["by_category"].items():
        print(f"  {cat:<10} {acc:.0%}")
    if args.record:
        out = HERE / "results" / f"{report['run_at'][:10]}-{report['backend']}.json"
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"recorded {out.relative_to(HERE.parents[1])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
