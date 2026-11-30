# Bluesky source end-to-end run — 2026-10-13

Pipeline proven: AT Protocol AppView searchPosts -> BlueskyCollector -> hash dedupe -> SQLite -> read back.

## Channel measurement (measured first, then implemented)

Probed on 2026-10-13 from this network:

| Endpoint | Result |
|---|---|
| `https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts` | **HTTP 403** (HTML block page). The public AppView host is not reachable from this network. |
| `https://api.bsky.app/xrpc/app.bsky.feed.searchPosts` | **HTTP 200**, unauthenticated JSON. Works key-free. |

**Verdict: implementable key-free** via `api.bsky.app` — that is the endpoint `listen_mvp/collectors/bluesky.py` uses. No account, app password, or OAuth. (searchActors on public.api.bsky.app also returned 200 in probing, but post search — the endpoint this collector needs — only went through on api.bsky.app.) Both measurements are recorded in the module docstring; if Bluesky gates search behind auth later, fetch() will surface the 401/403 as-is.

## Implementation notes

- Items: `external_id` = the post's at:// URI; `url` is rebuilt as https://bsky.app/profile/{handle}/post/{rkey}; `author` = handle; `text` = record.text; `published_at` = record.createdAt. Posts have no title, so `title` is empty by design.

## Run 1: fetch keyword "artificial intelligence"

- Command: `python3 -m listen_mvp.cli fetch --source bluesky --keyword "artificial intelligence"` (sort=latest, limit=25)
- Fetched: **25**
- Inserted into SQLite: **25**
- Skipped as duplicates: **0**
- DB total after run: **187** (162 before)

## Run 2: same keyword again (idempotency check)

- Fetched: 25, inserted: **0**, skipped as duplicates: **25**.

## Read-back samples (from SQLite)

1. lightnews.app, 2026-10-14 03:49 UTC — "Pope, neuroscientist flag AI threat — A leading neuroscientist and the pope warned that artificial intelligence could pos…" — https://bsky.app/profile/lightnews.app/post/3mxsncx3r3s23
2. jimlaurie.bsky.social, 2026-10-14 03:48 UTC — "Here in #Japan: Wave of cyberattacks leaves virtually no industry untouched…" — https://bsky.app/profile/jimlaurie.bsky.social/post/3mxsnaaim7k22
3. 15minutenews.com, 2026-10-14 03:46 UTC — "AI 'superchargers' terrorism threat: MI5 chief delivers chilling warning…" — https://bsky.app/profile/15minutenews.com/post/3mxsn5muu6s2t

## Unit tests

- tests/test_bluesky.py — **2/2 PASS** (fixture searchPosts payload: field mapping incl. URL reconstruction and createdAt parsing; empty payload). No network.
