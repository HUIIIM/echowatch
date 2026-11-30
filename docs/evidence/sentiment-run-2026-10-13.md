# Sentiment run — A1 baseline + A2 degraded path on the real database

Date: 2026-10-13 (round 2, batch 3-c)
Code: `listen_mvp/analysis/sentiment.py` (lexicon baseline, pluggable
LLM backend), `listen_mvp/analysis/llm.py` (`analyze`).
Data: `data/listen.db`, all 187 items.

## Backend actually used: lexicon (honest caliber)

No LLM API key exists in this environment. Variable **names** checked
(values never read): `ECHOWATCH_LLM_API_KEY`, `OPENAI_API_KEY`,
`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY` - all absent.
So every score below is the **offline lexicon baseline**
(`backend="lexicon"` on every result), and `analyze()` ran its
degraded path (`degraded=true`). No LLM call was made or claimed.
With a key set, the same entry points try the LLM first and fall back
to this baseline on any failure, relabeling the backend accordingly.

## Distribution over 187 items

- mean **+0.030**, median **0.000**, stdev 0.261, range [-0.667, +0.897]
- positive (score > 0.05): **23 (12.3%)**
- neutral (|score| <= 0.05): **143 (76.5%)**
- negative (score < -0.05): **21 (11.2%)**

Per source (mean score):

| source | n | mean |
|---|---|---|
| reddit | 22 | +0.193 |
| web | 1 | +0.750 |
| rss | 7 | +0.085 |
| gdelt | 75 | +0.033 |
| techcrunch | 7 | +0.021 |
| hn | 50 | -0.009 |
| bluesky | 25 | -0.088 |

The neutral bulk is expected baseline behavior: most headlines are
factual and contain no lexicon words. Opinion-heavy sources (reddit)
score highest; the single web item (a rendered quotes page) is not a
meaningful sample.

## Extreme samples (as produced, unedited)

Most positive:

- +0.90 [reddit] Your guide for r/TheoryOfCreation
- +0.90 [reddit] Where we're headed: A vision for our future
- +0.88 [reddit] SoundHound AI: It's Time to Turn Revenue Growth Into
  PROFIT - The Next Chapter Starts NOW!

Most negative:

- -0.67 [hn] Signal leaders warn agentic AI is an insecure,
  unreliable surveillance risk
- -0.62 [rss] MI5 chief warns of threats to UK from Russia, Iran
  and AI
- -0.50 [reddit] [Profile Review] for Fall 2028 MS applications

## A2 analyze() degraded-path samples (keyword "AI")

- [reddit] SoundHound AI post -> sentiment +0.875, relevance 1.0,
  topics [soundhound, revenue, cash, growth, now], summary = first
  sentence of the post, backend lexicon, degraded true.
- [rss] MI5 chief warns... -> sentiment -0.625, relevance 1.0,
  topics [threats, mi5, chief, warns, uk], summary = first sentence,
  backend lexicon, degraded true.
- [gdelt] Microsoft, Nvidia push AI agents onto personal computers ->
  sentiment 0.0 (no lexicon hits - honest zero), relevance 1.0,
  topics [microsoft, nvidia, push, ai, agents], summary falls back to
  the title (GDELT items carry no body), backend lexicon,
  degraded true.

## MCP wiring proof

`sentiment_trend(store, "AI", 14)` on this database now returns real
baseline means instead of "pending" (all rows `backend: "lexicon"`):

- 2026-10-08: count 4, mean +0.125
- 2026-10-10: count 20, mean +0.0917
- 2026-10-13: count 13, mean +0.0574
- 2026-10-14: count 23, mean +0.1219 (UTC day boundary)

Empty days return count 0, mean_score null, sentiment "no_data".

## Baseline caveats (stated, not hidden)

- The lexicon only fires on opinionated wording; factual headlines
  score exactly 0. It cannot read sarcasm, negation beyond a 2-token
  window, or non-English text (GDELT carries some; those items score
  on whatever English tokens appear).
- Long bodies dominate via raw token counts; headline tokens are
  double-weighted to compensate.
- This is a baseline caliber for plumbing and trend shape, not a
  substitute for the LLM backend in production judgments.
