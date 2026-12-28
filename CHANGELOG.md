# Changelog

All notable changes to EchoWatch. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning: [SemVer](https://semver.org/).

## [Unreleased]

### Changed — CI
- `release.yml` grants `contents: write` and `packages: write` to its release job only, not to the whole
  workflow; `demo-refresh.yml` has a 5-minute timeout.
- The DNA drift check (`.github/workflows/design.yml`) now compares the vendored `dna.css` against the
  pinned release `dna-v4.1.2` instead of upstream `main`, through a reusable-workflow pin that is
  reachable again and logs which upstream snapshot it compared. A DNA release no longer turns unrelated
  PRs red; adopting a new DNA version is one deliberate PR (re-copy plus `ref` bump).

## [1.0.0] - 2026-11-30

First public release, under the MIT licence. EchoWatch 1.0.0 is the self-hosted media and
brand monitoring system described in the README: 15 keyless sources, verdict-first dashboard,
JSON API and MCP server for AI agents, one SQLite file, no external account required. This
release carries everything listed below, previously developed in a private repository and
published with a fresh history after a full pre-publication audit (secret scan, third-party
asset removal, metadata review). Three web tests that read the real clock through the page
layer now seed their rows relative to it — pinned to fixed October dates, they had silently
aged out of the 30-day mentions window.

### Fixed — demo front page timed out
- At 7,000 mentions the overview and Events pages ran past the demo function's 30 s limit (504):
  story clustering compared every mention that shares a name with every other one. Story cards now
  come from the window's newest 400 mentions (`views.STORY_LIMIT`), and the page says so; verdicts,
  counts and receipts still use every mention. Events: 210 s -> 0.6 s; overview: 8.7 s -> 0.8 s.

### Added — standards gaps (#42)
- **Evals with recorded results** (`evals/`): a 70-case sentiment eval of the lexicon baseline
  (57.1% accuracy, macro-F1 0.572, per-category breakdown), re-checked by `tests/test_evals.py`.
- **Runbook** (`docs/RUNBOOK.md`): deploy, rollback, backup, restore with a drill log, key rotation,
  incidents. **Product one-pager** (`docs/PRODUCT.md`).
- **vertciti DNA stylesheet** (v4.1.0) vendored unchanged (`static/dna/`) and loaded under `ew.css`; the
  `Design system` workflow fails when the copy drifts from HUIIIM/.github.
- The verdict word ("Insufficient data") wraps instead of overflowing a 390 px phone (same fix as #40).
- **Dependency review** and **OpenSSF Scorecard** workflows (run while the repository is public, like
  CodeQL); CodeQL's write scope moved from the workflow to its job; **pre-commit** hooks mirroring CI.

### Fixed — public demo outage (#49)
- The sandbox demo answered 500 on every page once its copies filled the function's `/tmp`: every
  cookieless request (crawlers, probes) copied the whole, daily-growing snapshot. Reads now share one
  pristine copy and a private copy starts with a visitor's first change; copies are capped by a disk
  budget (`ECHOWATCH_SANDBOX_DISK_MB`, default 256) as well as by count, and one address starts at most
  10 an hour. When no copy fits, pages keep working and the change is refused with a 503.

### Security — hardening after the independent assessment (#38, #39)
- **Egress guard** (`netguard`): webhooks, feeds, config sources, seed pages and live search refuse
  loopback, private, link-local and cloud-metadata targets and re-check every redirect hop;
  `ECHOWATCH_ALLOW_PRIVATE_URLS=1` opts a LAN deployment back in.
- **Host check in open mode**: `serve` answers only to loopback names (+ `ECHOWATCH_ALLOWED_HOSTS`)
  while sign-in is off, closing DNS rebinding; it also refuses a non-loopback bind without sign-in
  unless `ECHOWATCH_ALLOW_OPEN_BIND=1`. `docker-compose.yml` publishes the port on `127.0.0.1` only.
- **Content-Security-Policy** on every page (`script-src 'self'`): all inline scripts and handlers moved
  to `static/ew.js`.
- Rate limits key on the proxy-appended `X-Forwarded-For` hop (`ECHOWATCH_PROXY_HOPS`), not the first.
- Below admin, alert destinations are masked to their host and `/api/v1/audit` is admin-only; the
  server's database path is shown to admins only; a failed sign-in no longer records the typed e-mail
  field unless it names an existing account.
- Collected links render only when `http(s)` (`javascript:` and friends are dropped); CSV exports quote
  cells starting with `= + - @`.
- Public demo: a mention whose link names its author (`bsky.app/profile/<handle>/…`) is shown without the link.
- Supply chain: base image pinned by digest, dependencies installed from a hashed lock file
  (`requirements-lock.txt`), gitleaks in CI, `permissions` and `timeout-minutes` on every job.
- The wheel and Docker image ship `static/ew.js` (package-data listed only `*.css`, so an installed
  copy lost print, confirmations and every script behaviour under the new CSP); a test now checks
  that every `/static/` file the templates load is packaged.

### Security — round 2 (deferred items from #41)
- **Revocable sessions**: the session cookie carries the person's session epoch. Signing out ends
  every session of that person (all devices), and a password change ends every session signed with
  the old password. Existing cookies from before this change are refused once (sign in again).
- **Sign-in lockout**: 5 failures for an account from one client address, or 20 from one address across
  all accounts, within 15 minutes lock sign-in for that account/address pair (or that address) until the
  window passes; the password is not even checked while locked, and the page says so. Failures from
  another address never lock the person out (counting per account alone let anyone lock a named account).
- **Shared-password sessions are revocable too**: a shared `ECHOWATCH_PASSWORD` cookie is signed with a
  key derived from the current password and a shared session epoch. Changing the password ends every
  shared session signed with the old one; signing the shared identity out ends every shared session on
  every device. Shared cookies issued before this change are refused once (sign in again).
- **Tamper-evident audit log**: every entry carries the SHA-256 of the previous one. `echowatch audit
  verify` recomputes the chain (exit 1 when an entry was edited or removed); `echowatch audit head`
  prints the newest hash to anchor outside the machine. Settings shows the chain state; existing
  entries are chained by the migration. Audit entries are shown to admins only.
- **LLM spend caps**: `ECHOWATCH_LLM_DAILY_CALLS` (default 500 per process per UTC day) and
  `ECHOWATCH_LLM_MAX_TOKENS` (default 800 per reply). Past the cap analysis falls back to the lexicon
  baseline, labeled as such.
- **Prompt injection**: mention text goes to the model inside marked data fences (look-alike markers
  are neutralised) with a system rule never to follow instructions inside them; MCP results flag
  mention text as untrusted, and the MCP prompt library says the same. Model replies stay clamped.

### Added
- **Keyboard**: `/` search, `?` shortcut table, `g` + letter to every page, ⌘K / Ctrl+K command
  palette (filter pages, or search mentions for what you typed). One registry drives keys, table
  and palette; keys never fire inside fields or while an input method is composing.

### Changed
- `/healthz` opens the database read-only and returns **503** with a reason when it cannot; the Docker
  `HEALTHCHECK` and uptime probes see the real state.
- Honest 404 / 500 / 503 pages (and JSON errors under `/api/`) with a request id; structured JSON
  logs with `request_id`, echoed as `X-Request-ID`.
- Story clustering is capped at the newest 400 mentions in a window (the page says when the cap
  applied) and memoised between collection rounds: the 30-day page on a 3,000-mention store went from
  about a minute to seconds.
- Schema migrations are versioned (`PRAGMA user_version`); SQLite runs in WAL mode with a 15 s busy timeout.
- Type checking (mypy) is blocking in CI; the package passes.
- Design tokens: no literal colours outside the token blocks; error flashes are red (failure), not orange
  (pointer); the only transition is `transform` at 110 ms; the English empty workspace no longer overflows
  at 390 px.
- Role changes need an explicit button; disabling a person asks for confirmation; mention filters apply
  with a button instead of on every select change (WCAG 3.2.2).

### Added — multi-user foundation and REST API
- **People and roles** (viewer / editor / admin): email + password sign-in, scrypt hashes, last-admin
  guard, disable ends sessions and tokens at once. First account is an admin and turns sign-in on.
  Settings → People & roles; `echowatch users list|add|set|disable|enable`.
- **Personal API tokens**: shown once, stored as SHA-256, read/write scope capped by the owner's
  role; work for the REST API, the dashboard and MCP over HTTP. Settings → API tokens;
  `echowatch tokens list|create|revoke`.
- **REST API v1** (`/api/v1/...`): situation, mentions (paged, filterable), triage, subscriptions,
  alert levels/rules/test/log, sources, audit, users; JSON errors; OpenAPI 3.1 at
  `/api/v1/openapi.json`; reference page at `/api/docs`.
- **Audit names the person** (`ops@acme.com`, `ops@acme.com (token)`, `mcp:ops@acme.com`) instead
  of "dashboard".
- `ECHOWATCH_PASSWORD` keeps working as a shared break-glass admin login next to accounts.

### Added
- **Alert channels**: Feishu/Lark, DingTalk and WeCom bots (with Feishu/DingTalk signing secrets) and
  email over SMTP (`mailto:` destinations, `ECHOWATCH_SMTP_*`), next to webhook JSON and Slack. The
  channel is detected from the destination; vendor error codes in HTTP 200 replies count as failures.
- **Send test** on every alert rule: delivers a marked test digest immediately and logs the result.
- **Display time zone** (Settings page or `ECHOWATCH_TZ`): every time on the dashboard in local time,
  storage and exports stay UTC.
- **Mentions paging**: 100 per page with previous/next, no more silent 200-row cap.
- **Briefs open and download** from the Briefs page (`/briefs/file/{name}`), served with a locked-down CSP.
- **Public demo mode** (`ECHOWATCH_DEMO=1`): read-only, pseudonymized authors, raw exports closed,
  per-client rate limit, demo banner. `render.yaml` + `deploy/demo-start.sh` deploy it with no disk.
- Vercel demo deployment (`vercel.json`, `api/index.py`, `deploy/vercel/build_snapshot.py`): read-only
  snapshot collected at build time, served by one Python function; no card or server needed.
- Static demo export (`deploy/static/export.py`): the read-only demo as plain files for any static
  host, with links rewritten and a clear note where search, filters and changes need a real server.
- `echowatch settings list|set`: headless setup of auto-collect, interval, retention, time zone.

### Fixed
- Demo mode closed the API reference (`/api/docs`, `/api/v1/openapi.json`); both are open now, and
  demo mode refuses every write method (PUT/PATCH/DELETE too), not only POST.
- `/alerts` took minutes on a store of ~1,000 mentions (stories clustered for every scope and never
  shown); story clustering itself is ~4x faster with identical results.
- Action results (`saved`, `error: …`) were never displayed; they now show on every page, translated.
- `echowatch subs add` with an existing name crashed with a traceback; it now exits `2` with a message.

### Changed
- Alert rule table migrates in place on first open (drops the json/slack-only constraint, adds
  `secret`); no action needed.
- Getting started now leads with the built-in scheduler instead of cron.
- Settings: the stale "rules are not persisted" panel is replaced by the time zone setting and
  LLM / SMTP setup hints.
- The `web` extra now pulls in `tzdata` so IANA time zones work on slim images and Windows.

## [0.2.0] — 2026-10-22

### Breaking
- Package renamed `listen_mvp` → `echowatch` (src layout). Commands: `echowatch` (the `listen`
  alias still works); MCP server: `echowatch-mcp` (was `python -m listen_mvp.mcp_server`).
- Python 3.11+ is required (the TOML config loader always needed `tomllib`; the declared 3.10 floor
  was wrong).
- Default database is `data/echowatch.db`; an existing `data/listen.db` keeps being used
  automatically. `ECHOWATCH_DB_PATH` overrides both.

### Added
- **Dashboard v2** (vertciti.com design DNA, DealDesk product spec): verdict-first situation page,
  evidence-quality score, measured/estimated/pending calibers, numbered zones with published
  thresholds; bilingual zh/en, light/dark, mobile, printable one-pager.
- **Triage inbox**: status, tags, notes, bulk actions, mute author; CSV export on the same filters.
- **Subscriptions** with a structured query builder (any/all/exclude/sources) and live 7-day preview.
- **Compare**: share of voice across subscriptions.
- **Graded alerts**: level = verdict; 12h dedupe with escalation; quiet hours; weekend mute; JSON or
  Slack webhooks with agent `next_calls`; delivery log including why nothing was sent.
- **AI answer visibility**: daily LLM answer snapshots, rank among alternatives, perception gap.
- **Verdict receipts** (`/api/receipt`) and **distance to the next level**.
- Timeline annotations; global mutes.
- **Data sources page**: per-source switches, collect now, built-in auto-collect scheduler (alerts
  checked every round), run log, CSV import, blind-spot declaration. `echowatch collect`, `import`,
  `prune`.
- Six keyless config-only sources: Google News, Mastodon, Lemmy, Stack Overflow, arXiv, GitHub Issues
  (15 total); polite per-source request spacing.
- Optional sign-in (`ECHOWATCH_PASSWORD`, signed 12-hour sessions), security headers, audit log
  (dashboard / CLI / MCP / scheduler), retention policy, backup download (`/backup.db`), first-run
  guide.
- MCP over token-gated streamable HTTP (`echowatch-mcp --http`) and a five-prompt library.
- AI answers across several models in one run (`--models`, `ECHOWATCH_LLM_MODELS`); AI
  recommendation share on Compare.
- Market analysis and roadmap.
- MCP tools `situation`, `list_subscriptions`, `triage_mention`; `item_key` in search results.
- CLI `serve`, `subs`, `alerts check`, `ai-answers`, `brief`, `backup`, `version`.
- `/healthz` and `/version`; Docker image runs as non-root with a `HEALTHCHECK`.
- Documentation set (getting started, user guide zh/en, concepts, configuration, CLI, MCP, HTTP
  API, architecture, operations, FAQ); community and security policies; CI lint + Python matrix,
  CodeQL, Dependabot, release workflow.

### Changed
- Volume ratio uses only sources with history before the window (a new source's backfill is no
  longer a spike); baseline is the 28-day mean.
- LLM transport refactored (`chat_text` added, `chat_json` unchanged).

### Security
- Same-origin guard on all form posts, same-site redirects only, 64 KB form cap, http(s)-only
  webhooks; all stored text HTML-escaped.

## [0.1.0] — 2026-10-14

### Added
- Collectors: Hacker News, GDELT, RSS/Atom, Reddit, Bluesky, config-defined sources (rss, json_api,
  html_list), headless rendering.
- Two-layer dedupe, SQLite store, FTS5 search, lexicon sentiment with labeled LLM backend,
  clustering, spike detection, threshold alerts with webhooks, cross-analysis.
- MCP server (4 tools), periodic briefs (Markdown + HTML/SVG), JSON dashboard routes, Docker.

[Unreleased]: https://github.com/HUIIIM/echowatch/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/HUIIIM/echowatch/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/HUIIIM/echowatch/releases/tag/v0.1.0
