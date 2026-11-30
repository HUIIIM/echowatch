"""One-shot proof that the LLM analysis backend really works.

Run in CI with ECHOWATCH_LLM_API_KEY set (repo secret). Fetches a few
live Hacker News items, runs them through the unified analysis entry
point, and prints the backend labels + outputs. Exits non-zero unless
at least one item comes back scored by the LLM backend itself
(backend label present, degraded == False). The key is never printed.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone

from echowatch.analysis.llm import analyze, llm_available
from echowatch.analysis.sentiment import score_item_detailed
from echowatch.collectors.hn import HNCollector


def main() -> int:
    print(f"llm_available: {llm_available()}")
    if not llm_available():
        print("PROOF FAILED: ECHOWATCH_LLM_API_KEY is not set")
        return 1
    items = HNCollector().fetch("AI", since=datetime(2026, 1, 1, tzinfo=timezone.utc))
    sample = items[:5]
    print(f"fetched {len(items)} live HN items; analyzing {len(sample)}")
    llm_hits = 0
    for item in sample:
        result = analyze(item, keyword="AI")
        detail = score_item_detailed(item)
        print(f"- title: {item.title[:80]!r}")
        print(f"  analyze.backend={result.backend} degraded={result.degraded}")
        print(f"  sentiment={result.sentiment} topics={result.topics}")
        print(f"  summary: {result.summary[:120]!r}")
        print(f"  score_item_detailed.backend={detail.backend} score={detail.score}")
        if result.degraded is False and result.backend == "llm":
            llm_hits += 1
    print(f"llm_backend_results: {llm_hits}/{len(sample)}")
    if llm_hits == 0:
        print("PROOF FAILED: every result degraded to the lexicon baseline")
        return 1
    print("PROOF OK: LLM backend produced real analysis results")
    return 0


if __name__ == "__main__":
    sys.exit(main())
