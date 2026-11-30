# Reddit source end-to-end run — 2026-10-13

Pipeline proven: reddit search RSS export -> RedditCollector -> hash dedupe -> SQLite -> read back.

## Channel measurement (measured first, then implemented)

Reddit's key-free surface was probed on 2026-10-13 from this network before any code was written:

| Channel | Result |
|---|---|
| `GET https://www.reddit.com/search.json?q=...` | **HTTP 403**, ~190 KB HTML block page. Unauthenticated JSON is closed; the old ".json" trick no longer works without OAuth. |
| `GET https://www.reddit.com/search.rss?q=...` | **HTTP 200**, Atom feed (~12 KB for limit=3). Works key-free. |

**Verdict: implementable key-free, via the RSS/Atom export** — that is what `listen_mvp/collectors/reddit.py` uses. No account, no app registration, no OAuth. If the RSS export is ever closed too, the only remaining route is the official API with OAuth app credentials; that route is deliberately not implemented (recorded in the module docstring).

## Implementation notes

- Feed entries mix subreddits (id `t5_*`) with posts (id `t3_*`); only posts are kept.
- Post bodies arrive as escaped HTML in `<content>` and are cleaned to plain text by the shared feed parser. Link-post entries carry Reddit's own footer text ("submitted by /u/… to r/… [link] [comments]") — that is the feed's real content, stored as-is.
- Author is stored without the "/u/" prefix.

## Run 1: fetch keyword "artificial intelligence"

- Command: `python3 -m listen_mvp.cli fetch --source reddit --keyword "artificial intelligence"` (sort=new, limit=25)
- Fetched (posts only, after t5_ filtering): **22**
- Inserted into SQLite: **22**
- Skipped as duplicates: **0**
- DB total after run: **162** (140 before)

## Run 2: same keyword again (idempotency check)

- Fetched: 22, inserted: **0**, skipped as duplicates: **22**.

## Read-back samples (from SQLite)

1. "Sridhar Vembu, Chief Scientist at Zoho on Tuesday gave a grim update for Zoho employees…" — /u/BusinessToday in r/BusinessTodayNews, 2026-10-14 03:41 UTC — https://www.reddit.com/r/BusinessTodayNews/comments/1x5h5rp/
2. "Progreso nga ba, o Unti-unting Pagkawala? (Opinyon tungkol sa AI, trabaho, at mga komunidad)" — /u/AdAltruistic6046 in r/AIDiscussion, 2026-10-14 03:37 UTC — body text stored in full.
3. "Your guide for r/TheoryOfCreation" — /u/kennithc, 2026-10-14 03:34 UTC.

## Unit tests

- tests/test_reddit.py — **2/2 PASS** (fixture Atom feed in the real search.rss shape: t5_ filtering, author prefix strip, HTML cleaning, timestamps; empty feed). No network.
