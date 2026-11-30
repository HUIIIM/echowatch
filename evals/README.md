# Evals

Measured behaviour of EchoWatch's analysis backends, with the results recorded in this folder rather
than claimed. Each eval has a case file, a runner and a `results/` folder of dated runs.
`tests/test_evals.py` re-runs the offline ones and fails when the numbers drift from the latest
recording, so a change to a backend has to come with a new recorded run.

## Sentiment (`sentiment/`)

The dashboard labels each mention positive, neutral or negative (lexicon baseline, labelled
"estimated" on every page). This eval measures how often that label is right.

```bash
python evals/sentiment/run.py --record                 # lexicon baseline, offline, deterministic
ECHOWATCH_LLM_API_KEY=... python evals/sentiment/run.py --backend llm --record
```

**Cases:** 70 short mentions, ten in each of seven categories. They were written and labelled for this
eval by the author (a Claude session), so this is a regression check of known behaviour classes, not
an external benchmark, and it is too small to separate close results.

### Latest results

Lexicon baseline, 2026-11-02 ([results/2026-11-02-lexicon.json](sentiment/results/2026-11-02-lexicon.json)):
**accuracy 57.1%, macro-F1 0.572.**

| Category | Accuracy | What it shows |
|---|---|---|
| praise | 100% | plain positive wording works |
| complaint | 90% | plain negative wording works ("doubles prices" carries no lexicon word) |
| factual | 100% | neutral news stays neutral |
| negation | 50% | single negators flip the next word; "never recommend", "didn't fix", "no complaints" do not |
| mixed | 20% | "great features, but outrageous pricing" sums both halves instead of weighing the turn |
| hard | 10% | sarcasm, slang ("sick", "killer", "on fire") and domain words ("fraud" in a fraud product) |
| chinese | 30% | the lexicon is English-only: every Chinese mention scores neutral (the 3 hits are the neutral cases) |

| Class | Precision | Recall |
|---|---|---|
| pos | 0.70 | 0.52 |
| neu | 0.38 | 0.93 |
| neg | 0.81 | 0.45 |

**What this means for the product.** When the baseline says negative it is usually right (precision
0.81), but it misses more than half of the negative mentions (recall 0.45), mostly into "neutral". So the
verdict's negative share is a floor, not an estimate, and Chinese-language monitoring gets no sentiment
signal at all from the baseline. Both are reasons the pages label sentiment "estimated".

**LLM backend:** not run yet. It needs `ECHOWATCH_LLM_API_KEY`, which this environment does not have.
The runner refuses to record an LLM result when every call fell back to the lexicon, so a missing key
cannot produce a misleading file.
