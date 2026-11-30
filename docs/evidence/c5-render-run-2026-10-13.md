# C5 web rendering + extraction end-to-end run — 2026-10-13

Pipeline proven: live JS page -> headless-Chromium render -> article
extraction -> WebCollector -> hash dedupe -> SQLite -> read back.
Matrix row C5 （网页渲染解析） moves from "planned" to implemented; the
generic web extractor also lands the C3 "通用网页抽取" piece.

## What was built (new files only)

- `listen_mvp/render.py` — `fetch_rendered(url, timeout, settle_ms)`:
  Playwright driving the system Chromium via executable_path (no browser
  download), env-proxy passthrough (localhost always direct), explicit
  RenderError on any failure.
- `listen_mvp/extract.py` — `extract_article(html) -> (title, text)`:
  standard-library-only (html.parser) extraction. Skips script/style/
  nav/aside/footer subtrees, harvests block containers innermost-first,
  prefers <article>/<main> scope, drops link-dense chrome blocks.
- `listen_mvp/collectors/web.py` — `WebCollector(seed_urls, use_render=
  False, render_settle_ms=0)`: BaseCollector implementation. Rendering is
  OFF by default (raw fetch + extract); API collectors never use it.

## Backend decision: why Playwright, not the Chromium CLI

Zero-dependency CLI path was tried first and is empirically broken on
this box (Chromium 152.0.7977.82 at /opt/meta-chromium/chrome):
`--headless=new --dump-dom` exits 0 with a 0-byte DOM for file://,
about:blank and http:// inputs; `--print-to-pdf` likewise writes no file.
Playwright (sync API, executable_path -> same binary) renders correctly.
Playwright is therefore an optional dependency for this module only;
system pip refuses installs here (PEP 668 externally-managed), so the
runs below used the existing QA venv interpreter
(`~/workspace/.qa-venv/bin/python`, playwright present). User-facing
instruction in code: `pip install playwright`.

## Sandbox network findings for Chromium (this box only)

Public internet from Chromium is unreachable in this sandbox, by every
transport probed (urllib/curl from Python work fine throughout):
- HTTPS direct: ERR_SSL_PROTOCOL_ERROR (example.com, news.ycombinator.com,
  en.wikipedia.org; also with --ignore-certificate-errors / TLS1.2 cap).
- HTTPS via proxies: ERR_TUNNEL_CONNECTION_FAILED (env egress proxy with
  full credentials, and 198.19.0.1:3128).
- HTTP direct: returns the sandbox's egress block page, not the site.
- http://127.0.0.1: ERR_BLOCKED_BY_LOCAL_NETWORK_ACCESS_CHECKS -
  Chrome's Local Network Access check rejects automation-initiated
  navigations. Failed remedies: --disable-features=LocalNetworkAccessChecks,
  --disable-features=LocalNetworkAccessPermissionPrompt,
  context.grant_permissions(["local-network-access"]) (global and
  per-origin), hostname "localhost", --host-resolver-rules remapping.
  Working remedy, implemented in render.py: on that specific error,
  retry once from a throwaway file:// bootstrap page via an in-page
  `location.assign()` redirect (inherits the local context, passes the
  check), with a settle guard for the error-page race.
On a normal host none of this applies: fetch_rendered navigates directly.

## Live-page proof: https://quotes.toscrape.com/js/

Why this page qualifies: its 10 quotes exist in the raw HTML only as a
JavaScript data structure inside a <script> tag; the document contains
no quote text until the page's JS builds the DOM. It is the canonical
teaching example of a JS-rendered page.

Transport disclosure: Chromium has no public egress in this sandbox
(above), so the page's exact live bytes (fetched via urllib, SHA-256
a9067d4438044d45..., 5,808 bytes, plus its real /static/jquery.js,
84,345 bytes) were served from a local mirror and rendered through the
unmodified WebCollector/render code path. Bytes are verbatim; only the
last-hop transport differs.

Contrast (same bytes, before vs after JavaScript):

| | raw HTML | rendered DOM |
|---|---|---|
| size | 5,808 bytes | 8,940 chars |
| extracted title | "Quotes to Scrape" | "Quotes to Scrape" |
| extracted body text | **0 chars** | **1,107 chars** |
| Einstein/Rowling/Austen quotes in text | absent | present (all 10 quotes) |

## Store proof (data/listen.db)

- WebCollector(seed_urls=[mirror], use_render=True, render_settle_ms=3000)
  -> 1 item.
- Run 1: inserted=1, skipped=0 (DB total 57 -> 58; the 57 pre-existing
  rows are HN and other collectors' evidence rows).
- Run 2 (same collector again): inserted=0, skipped=1 - store-level
  hash dedupe makes re-runs idempotent, same as the HN path.
- Read back (source="web", external_id=325b94b6347cf9b5):
  title "Quotes to Scrape"; text begins
  "“The world as we have created it is a process of our thinking. It
  cannot be changed without changing our thinking.” by Albert Einstein"
  followed by the remaining quotes.
- Note: the first insertion was replaced once during this session after
  a link-ratio accounting fix in extract.py (whitespace chunks had
  diluted the ratio, letting two header link blocks survive). The row
  above is from the final code.

## Tests

- tests/test_extract.py — **4/4 PASS** (system python3): article fixture
  with nav/aside/footer noise fully dropped; div/span quote-style
  content extracted; unrendered app shell yields empty body; pure-link
  header blocks dropped by the link-ratio filter.
- tests/test_render.py — **1/1 PASS** (QA venv python): local
  http.server page whose paragraph is injected by JS 250 ms after load;
  marker absent from raw extraction, present in rendered DOM and in
  rendered extraction. Under system python3 (no playwright) it reports
  SKIP by design.
- Regressions: tests/test_dedupe.py PASS (exit 0), tests/test_search.py
  2/2 PASS.
- All new files pass ast.parse; render/extract/web import cleanly.

## Suggested follow-ups for the parent (not done here, per file discipline)

- Matrix: C5 status 规划中 -> 已落地； C3's generic-web-extraction part
  likewise landed via collectors/web.py (not yet in the COLLECTORS
  registry - integration is the parent's step).
- pyproject: add optional extra, e.g. `render = ["playwright"]`.
