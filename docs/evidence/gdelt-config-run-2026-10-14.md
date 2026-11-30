# GDELT config source live run — 2026-10-14

The GDELT template had only ever passed config-load validation; this
run takes it live through the config path (previously, GDELT data was
collected by the code collector — evidence/gdelt-run-2026-10-13.md).

## Instantiation

`configs/gdelt-news.toml`, copied from `configs/templates/gdelt.toml`
with the template's real DOC 2.0 parameters unchanged (mode=ArtList,
format=json, maxrecords=75, sort=DateDesc; [fields] id=url, title,
url, author=domain, text=title, published=seendate). One deliberate
deviation: the source is named **gdelt-news**, not the template's
"gdelt" — a code collector named "gdelt" exists and code sources
shadow config sources of the same name in the CLI, so a config named
"gdelt" would never execute. `cli sources` confirms:
`gdelt-news kind=config type=json_api cadence_minutes=240`.

## Live run through the config path (completed)

Command: `python3 -m listen_mvp.cli fetch --source gdelt-news
--keyword "artificial intelligence"` (default environment egress)

Result: **fetched=75, after_dedupe=75, inserted=0, skipped_dup=75,
db_total=187**

Reading of this result, stated plainly: the config collector fetched
GDELT's current 75-article result set for the keyword and every
article was already in the store — they are the same articles the
code collector stored on 2026-10-13 (GDELT's DateDesc window still
returns them; content-hash dedupe matched all 75). The first three
stored rows are byte-identical to the 2026-10-13 read-back samples
(indiatimes.com family-wealth/AI story; jowhar.com Anthropic story;
jpost.com NAZA story). So the full config pipeline — TOML load →
ConfigCollector → DOC 2.0 request → field mapping (including
seendate parsing) → hash dedupe → store — ran live end-to-end, and
cross-path dedupe between the config source and the code source is
proven by the 75/75 match. What this run did NOT produce is fresh
insertions under the gdelt-news source name.

## Fresh-keyword insert pair (blocked by provider rate window)

A second keyword ("semiconductor"), chosen because none of its
results could already be stored, was attempted **7 times** across the
session, alternating both of this box's egresses via environment
variables only (no collector changes):

| attempt | egress | outcome |
|---|---|---|
| 1 | default (env proxy) | HTTP 429 |
| 2 | http://198.19.0.1:3128 | HTTP 429 |
| 3 | default | HTTP 429 |
| 4 | 198.19.0.1:3128 | HTTP 429 |
| 5 | default | accepted, then `IncompleteRead` (15,803 bytes streamed, connection dropped) |
| 6 | default | HTTP 429 |
| 7 | 198.19.0.1:3128 (after ~3 min pause) | HTTP 429 |

GDELT's stated rule is one request per 5 seconds **per egress IP**;
both of this box's egress IPs are shared with other tenants and their
budgets stayed exhausted (the same condition documented on
2026-10-13, when the second egress happened to be open). Attempt 5
shows the window flickers — one request was accepted — but it did
not stay open long enough to complete a fetch pair, and further
hammering would itself abuse the provider's limit, so the pair was
not forced.

Status, honestly: the gdelt-news config source is **live-proven for
fetch/parse/dedupe**; its **fresh-insert + idempotent-re-run pair is
still outstanding**, blocked only by GDELT's per-IP rate budget on
shared egress. The insertion code path is the same Store used by
every source (and was exercised 28 times this session by the
npr-text config source) — but that is not counted as gdelt-news
insertion proof. Re-run when an egress window opens:
`python3 -m listen_mvp.cli fetch --source gdelt-news --keyword
"semiconductor"` twice in a row; expect inserted≈75 then
inserted=0/skipped=75.
