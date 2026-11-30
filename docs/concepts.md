# Concepts & calibers

EchoWatch is built on a few fixed definitions. The dashboard, the briefs, the alerts, the CSV export
and the MCP tools all use exactly these — one caliber, everywhere. Thresholds live in
`src/echowatch/web/views.py` and are printed in the dashboard's Zone 7.

## Mention

One collected item (a post, article, story or comment) from one source. Its identity is the
**item key** `"<source>:<external_id>"` — the key used by search results, triage, CSV and MCP.

Mentions are deduplicated twice on the way in: an exact content hash (a unique index in SQLite) and
a text-similarity pass. Re-running a collector never stores a mention twice.

## Scope and subscription

A **scope** is the set of mentions a number is computed over: everything, one keyword, or one
**subscription**. A subscription is a structured query:

| Part | Meaning |
|---|---|
| Any of | at least one of these terms must appear |
| Must also contain | every one of these terms must appear |
| Exclude | none of these terms may appear |
| Sources | limit to these sources (none selected = all) |

Latin terms match whole words (`acme` does not match `acmesoft`); CJK terms match as substrings.
Title, body and author are searched; HTML tags and entities are stripped first.

**Mutes** (an author or a term) remove mentions from *every* scope, page, alert and export at once.

## Window

The period a verdict is computed over: `24h`, `7d` (default on the dashboard) or `30d`, ending now.
Alerts always use `24h`.

## Verdict

The answer to "do I need to act on this right now?" — one of five levels:

| Verdict | Rule (first match wins) |
|---|---|
| **Insufficient data** | fewer than 5 mentions in the window |
| **Alert** | volume ≥ 3.0× baseline **and** negative share ≥ 30% |
| **Elevated** | volume ≥ 2.0× baseline **or** negative share ≥ 35% |
| **Watch** | volume ≥ 1.5× baseline **or** negative share ≥ 20% |
| **Calm** | none of the above |

Each verdict lists the reasons that fired, and the **distance to the next level**: exactly how many
more comparable mentions, or how many more negative mentions, would move it up one level (for
*alert*, both conditions are needed together).

## Baseline and volume ratio

**Baseline** = mean daily mentions over the 28 days *before* the window × the window's length in
days. The **volume ratio** = mentions in the window ÷ baseline (baseline floored at 1).

Mean, not median: monitoring history is sparse, and a median of zero-mention days would turn any
single mention into an "infinite" spike.

**Newly connected sources are excluded from the ratio.** A source whose first stored mention falls
inside the window has no history; its backfill would otherwise read as a spike the day it is switched
on. Those mentions still count everywhere else, and the verdict names the excluded sources. When
*every* mention in the window comes from new sources the ratio is unknown (shown as "—"), not 0.

## Sentiment

Each mention gets a score in [−1, +1]. Polarity is the sign: > 0 positive, < 0 negative, exactly 0
neutral. **Negative share** = negative mentions ÷ all mentions in scope.

The dashboard always scores with the **lexicon baseline** (headline words weighted double, negation
handled). It never fans out one paid LLM call per mention per page view. When an LLM key is
configured, briefs and MCP tools may use the LLM backend; every result names the backend that
produced it, and a failed LLM call falls back to the lexicon *with that label*, never silently.

## Evidence quality (0–100)

How hard the evidence is — **not** how bad things are. A frightening verdict on 6 mentions from one
source should not be read like one on 600 mentions from five sources.

| Part | Max | Full marks when |
|---|---|---|
| Sample size | 30 | ≥ 50 mentions in the window |
| Source spread | 20 | ≥ 3 sources |
| Comparable baseline | 25 | every mention comes from a source with history |
| Sentiment backend | 5 | (lexicon baseline) |
| Freshness | 20 | newest mention ≤ 6 hours old (≤ 24h: 12, older: 4) |

Bands: ≥ 75 high, ≥ 50 medium, otherwise low.

## Caliber tags

Every number on every surface carries one of three tags (the vertciti brand's status material):

| Tag | Meaning | Examples |
|---|---|---|
| ■ **Measured** (green) | an exact count from the local store | mentions, sources, shares of voice |
| ■ **Estimated** (yellow) | a model's estimate | lexicon sentiment, story clusters, AI answers |
| □ **Pending** (outline) | not wired yet | shown as "—" |

## Story

A cluster of mentions about the same thing (title entities + token overlap, union-find). The
dashboard lists clusters with ≥ 2 mentions; each shows its size, negative share, first-seen source and
a sparkline.

## Spike day

A calendar day whose mention count is ≥ 1.5× the median of the other days in the span (and ≥ 2
mentions). Same computation as the brief and the `hot_events` MCP tool.

## Verdict receipt

A SHA-256 digest of: the caliber version, the scope, the window, the window end (to the minute), all
thresholds, the sorted item keys in the window, and the verdict. Same inputs → same receipt on any
machine; change any input and the receipt changes. Use it to prove a verdict was not edited after the
fact, or to check that two systems saw the same data. Available on the dashboard, at
[`/api/receipt`](http-api.md) and from the `situation` MCP tool.

## Caliber version

`CALIBER_VERSION` (currently `2026-10-22.1`) is bumped whenever a threshold or formula changes.
Receipts made under different versions are not comparable.

## Alert level

An alert's level **is** the 24h verdict of its scope (watch < elevated < alert). There is no second
set of alert thresholds. See [Operations › Alerts](operations.md#alerts) for routing, dedupe and
quiet hours.

## AI answers and perception gap

**AI answers** are dated snapshots of what the configured LLM replies to three fixed questions about
a scope (what it is; criticisms and risks; recommended alternatives). They are stored apart from
mentions and never feed counts, spikes or alerts.

**Perception gap** = mean sentiment of the latest model answers − mean sentiment of real mentions
in the last 30 days. Positive: models are kinder than the conversation. Negative: models amplify the
criticism.
