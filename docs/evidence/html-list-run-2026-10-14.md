# html_list full-text upgrade — live run 2026-10-14

What changed: config-driven `html_list` sources used to store
link-only items (anchor text as title, no body). They now fetch every
harvested link and run it through the article extractor
(`listen_mvp/extract.extract_article`), so items carry full body text.
Controlled per source by `full_text` (boolean, default **true**;
`full_text = false` restores link-only behavior). A link whose page
fails to fetch or extract keeps its link-only item — one bad page
never fails the fetch. Implementation: `collectors/from_config.py`
(`_add_full_text`, wired into `ConfigCollector.fetch` before the
client-side keyword filter, so body text also participates in keyword
matching).

## Unit tests (no network, fixture pages)

tests/test_html_list.py — **5/5 PASS**:
- full text default on: fixture list page + article pages → bodies
  extracted (>300 chars, marker sentences present), duplicate link
  collapsed, mailto filtered, anchor text kept as title of record;
- broken link (fetch raises) → item still present, link-only;
- `full_text = false` → no article fetches at all (call log = list
  page only), all items link-only;
- keyword filter matches a word that occurs only in a body text;
- `full_text = "yes"` (non-boolean) → precise ConfigError.

Regression: tests/test_config_loader.py still **8/8 PASS**.

## Live run: NPR text edition (configs/npr-text.toml)

Source: `name = "npr-text"`, `type = "html_list"`,
`url_template = "https://text.npr.org/"`, `full_text = true`.
The text edition is a story index whose article pages are plain-text
HTML; the index carried 28 anchored links at run time.

- Run 1: `python3 -m listen_mvp.cli fetch --source npr-text --keyword ""`
  → **fetched=28, after_dedupe=28, inserted=28, skipped_dup=0,
  db_total 187 → 215** (~65 s wall: 28 sequential article fetches).
- Full-text yield: **28/28 stored items have body text (100%)**,
  link-only 0.
- Run 2 (immediately after): **fetched=28, inserted=0,
  skipped_dup=28** — re-runs are idempotent through the same
  hash-dedupe/store path as every other source.

## Stored samples (source = "npr-text", read back from SQLite)

| text chars | title (anchor text) |
|---:|---|
| 10,794 | 'They're stealing from the poor': A major source of SNAP fraud robs recipients… |
| 3,959 | The Trump administration warns Ukraine it could cut off intel, Zelenskyy says |
| 31,961 | The skincare scheme that led to consumer complaints, lawsuits and a federal… |
| 1,612 | VIDEO: The skincare sample is free. What happens next can cost thousands |

Body sample (SNAP story): begins "By Juliana Kim \n\n Wednesday,
October 14, 2026 • 5:00 AM EDT \n\n 'They're stealing from the
poor': A major source of SNAP fraud robs recipients of…" — real
byline/date/lede, not navigation chrome.

## Honest notes

- The harvester takes every anchored link with text, including site
  chrome: one of the 28 items is the "Go To Full Site" nav link (its
  target's extracted text is stored, 27,498 chars). Sources that care
  should use the keyword filter or a code collector; this is the
  documented behavior of the generic harvester, unchanged by this
  upgrade.
- Body lengths run long on NPR text pages (they bundle related
  coverage); extraction faithfully stores what the page carries.
- Sequential fetching is deliberate (politeness); a 28-link index
  takes about a minute.
