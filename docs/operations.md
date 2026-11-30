# Operations

## Deploy

### Docker Compose (recommended)

```bash
cp .env.example .env
docker compose up -d                       # dashboard on :8321, data in ./data
docker compose run --rm cli version
```

The image runs as a non-root user (uid 10001), stores data in the `/app/data` volume
(`ECHOWATCH_DB_PATH=/app/data/echowatch.db`) and has a `HEALTHCHECK` against `/healthz`.
`env_file` with `required: false` needs Docker Compose ≥ 2.24.

### systemd (bare metal)

```ini
# /etc/systemd/system/echowatch.service
[Unit]
Description=EchoWatch dashboard
After=network-online.target

[Service]
User=echowatch
WorkingDirectory=/srv/echowatch
EnvironmentFile=-/srv/echowatch/.env
ExecStart=/srv/echowatch/.venv/bin/echowatch serve --host 127.0.0.1 --port 8321
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/srv/echowatch/data

[Install]
WantedBy=multi-user.target
```

## Exposing the dashboard

Create accounts before exposing the dashboard (`echowatch users add --email you@acme.com`, then
add people in Settings): sign-in becomes required, everyone has their own login and role, and the
audit log names the person. `echowatch serve` **refuses** to listen on a non-loopback address while
sign-in is off (set `ECHOWATCH_ALLOW_OPEN_BIND=1` only on a network you trust). While it is open on
localhost it also answers only to loopback Host names (plus `ECHOWATCH_ALLOWED_HOSTS`), which stops a
malicious web page from reaching it through DNS rebinding. Sessions last 12 hours; failed sign-ins are slowed and audited.
`ECHOWATCH_PASSWORD` remains as a shared admin login. For SSO, keep the default `127.0.0.1` bind
and put it behind a reverse proxy that authenticates (OAuth proxy, SSO) and terminates TLS. Never publish
port 8321 directly to the internet without one of the two. Form posts are CSRF-guarded by Origin/Referer
checks, which assumes the proxy preserves the `Host` header.

## Scheduling

**Built-in:** `echowatch serve` runs a scheduler that is idle until you switch on **Auto-collect** on
the Sources page. Each round collects every enabled source × every subscription term, evaluates
alert rules, and applies the retention policy. Settings take effect without a restart.

**External (cron / systemd timers)** — equivalent, and the choice when the dashboard is not always
running:

```cron
# collect: enabled sources x subscription terms, rate-limit polite
0  * * * *  cd /srv/echowatch && .venv/bin/echowatch collect
# retention
45 3 * * *  cd /srv/echowatch && .venv/bin/echowatch prune --days 365
# alerts
*/15 * * * * cd /srv/echowatch && .venv/bin/echowatch alerts check --base-url https://echowatch.internal
# weekly brief, Monday 07:00
0 7 * * 1   cd /srv/echowatch && .venv/bin/echowatch brief --keyword "Acme" --period 7d
# AI answer snapshot, daily (needs an LLM key)
30 6 * * *  cd /srv/echowatch && .venv/bin/echowatch ai-answers --scope "Acme"
# nightly backup, keep 14
15 3 * * *  cd /srv/echowatch && .venv/bin/echowatch backup --to backups/echowatch-$(date +\%F).db && ls -1t backups/*.db | tail -n +15 | xargs -r rm
```

Docker: replace `.venv/bin/echowatch` with `docker compose run --rm cli`.

## Alerts

- Level = the 24h verdict of the rule's scope. Minimum level per rule.
- Same or lower level within 12 hours → `deduped`; escalation → sent immediately.
- Quiet hours / weekend mute → `held_quiet` (recorded, not sent).
- No destination → `recorded` (visible on the Alerts page only).
- Delivery error, non-2xx, or a Feishu/DingTalk/WeCom error code in a 200 body → `failed` with the
  error; failures never count as delivered.
- **Send test** on the Alerts page → `test_ok` / `test_failed`; tests ignore level, dedupe and
  quiet hours and never count as a delivery.
- `echowatch alerts check` exits `1` when any delivery failed — let cron mail you.

## Public demo

`ECHOWATCH_DEMO=1` turns an instance into a public showcase that needs no sign-in:

- every form post is refused with a "demo: read-only" notice (sign-in excepted);
- authors are replaced by stable pseudonyms (`user-3fa2c1`) on every page and in CSV exports;
- `/backup.db` and the raw JSON `/api/*` routes return 403 (`/api/receipt` stays open);
- each client (first `X-Forwarded-For` hop) gets 120 requests a minute, then `429`;
- a yellow banner says it is a demo and links to self-hosting.

Keep the data fresh by turning auto-collect on *before* enabling demo mode (or seed the database
elsewhere and copy it in). Do not set `ECHOWATCH_PASSWORD` on a public demo.

**As a static site (any static host - Netlify, GitHub Pages, S3):** the demo is read-only, so
[`deploy/static/export.py`](../deploy/static/export.py) can render it to files: it drives the app
in-process in demo mode, crawls every page reachable from the navigation (filters, windows, paging,
both languages), rewrites links to the saved files and writes `netlify.toml` and `_headers`.
Search, filters and changes cannot run on a static host, so the export tells visitors that instead
of failing silently. Refresh by re-running the snapshot and the export, then redeploying.

```bash
python3 deploy/vercel/build_snapshot.py                 # fresh live snapshot -> deploy/vercel/demo.db
python3 deploy/static/export.py --out /tmp/echowatch-site
python3 deploy/static/check_layout.py --site /tmp/echowatch-site --shots /tmp/shots   # gate: must print 0 problems
deploy/static/check_contrast.sh /tmp/echowatch-site     # gate: must print 0 failing run(s); CI runs it on every PR
```

`check_layout.py` opens the main pages in both languages at phone, tablet, desktop and wide
widths in a real browser and fails on horizontal scroll, an overgrown header, cut-off navigation
or script errors. Do not deploy an export that fails it; look through the screenshots before
deploying.

`check_contrast.sh` (needs node and the `playwright` package on `NODE_PATH`) checks every visible
text on the same pages, in both languages, light and dark, phone and desktop, against the colour
actually painted behind it - disabled controls and placeholders included, since that is where
faded "off" states turned unreadable on iPhone. Anything below WCAG AA fails the gate.

**On Vercel (no card, no server):** [`vercel.json`](../vercel.json) deploys the demo as one Python
function. The build step ([`deploy/vercel/build.sh`](../deploy/vercel/build.sh)) vendors the
dashboard's packages into `deploy/vercel/pydeps` (Vercel installs a function's packages from
`pyproject.toml`, where they are the optional `[web]` extra it never selects), then
[`build_snapshot.py`](../deploy/vercel/build_snapshot.py) seeds the demo subscriptions and runs one
live collection; the function
([`api/index.py`](../api/index.py)) serves that read-only snapshot. Serverless functions cannot run the
built-in scheduler, so every redeploy refreshes the data (connect the repo and each push to `main`
redeploys; add a daily Deploy Hook call for a daily refresh).

The public demo runs as the sandbox at https://demo.vertciti.com; the earlier static snapshot at
`echowatch-demo.netlify.app` now only redirects there (a Netlify `_redirects` rule).

**Hands-on sandbox (`ECHOWATCH_SANDBOX=1`):** the same Vercel project, with one environment
variable, becomes a demo visitors can use rather than only read. Each visitor gets a private copy of
the snapshot keyed to a cookie ([`web/sandbox.py`](../src/echowatch/web/sandbox.py)): they can add
subscriptions, triage and mute mentions, write alert rules, annotate and generate briefs, and nobody
else sees it. One outbound action is open: **Search the web now** on the mentions page fetches one
word from Hacker News, Bluesky and Google News (the Chinese edition for CJK words) into the visitor's
copy - 3 per visitor and at most 6 attempts per client address per hour. Everything else that leaves
the copy stays closed: scheduled collection, webhook and email delivery (including test sends), LLM
calls, users and tokens, CSV import, purges, backups and the raw API. Authors stay pseudonymized. A visitor's copy starts with their first change; until then pages come from
one shared copy, so crawlers and probes cost no disk. Copies are dropped after 6 idle hours or past 40 at
once (oldest first), or sooner when they would outgrow `ECHOWATCH_SANDBOX_DISK_MB` (default 256; the function's `/tmp`
is small and the snapshot grows daily). One address starts at most 10 copies an hour. When no copy fits,
reading keeps working and the change is refused with a 503. The banner has a **Reset** button. Set in the Vercel project:

| Variable | Value |
|---|---|
| `ECHOWATCH_SANDBOX` | `1` |
| `ECHOWATCH_TZ` | e.g. `Asia/Shanghai` |
| `ECHOWATCH_SESSION_SECRET` | a long random string (salts the author pseudonyms) |

Daily data refresh: Vercel Cron (`vercel.json` `crons`) calls `/_demo/refresh` every day at 21:17 UTC
(05:17 Asia/Shanghai), which asks the project's Deploy Hook for a rebuild. Each build collects the last
two days and first reads the previous snapshot's mentions back from the live demo, keeping 31 days, so
the history grows to a real month instead of restarting at two days. Both paths are in
[`api/_deploy.py`](../api/_deploy.py) and answer 404 unless their secret is set. Set in the Vercel project
(Production and Preview; mark the secrets Sensitive):

| Variable | Value |
|---|---|
| `ECHOWATCH_DEPLOY_HOOK` | the Deploy Hook URL (Settings > Git > Deploy Hooks, branch `main`) |
| `CRON_SECRET` | a long random string; Vercel Cron sends it as a bearer token |
| `ECHOWATCH_SNAPSHOT_FROM` | the live demo, e.g. `https://demo.vercel.app` or your domain |
| `ECHOWATCH_SNAPSHOT_TOKEN` | a long random string (32+ characters) guarding `/_demo/snapshot` |

Without the last two every build starts empty (two days of history). The `Demo refresh` workflow
(`.github/workflows/demo-refresh.yml`) stays as a manual "rebuild now" button using the repository secret
`VERCEL_DEMO_DEPLOY_HOOK`.

A serverless platform may run several instances; a visitor whose requests land on another instance
starts a fresh copy there. At demo traffic one warm instance serves everyone.

**Ready-made:** [`render.yaml`](../render.yaml) deploys the demo on Render, and
[`deploy/demo-start.sh`](../deploy/demo-start.sh) works on any container host. On every boot the
script creates the demo subscriptions (`ECHOWATCH_DEMO_SUBS="Name=term, term; Name2=term"`), switches
auto-collect on, sets retention and the display time zone, then serves on `$PORT`. It needs no
persistent disk: the first collection round starts within a minute.

## Backups and restore

```bash
echowatch backup --to backups/echowatch-$(date +%F).db     # online, consistent, integrity-checked
```

Or download one from **Settings › Backup & retention** (`/backup.db`). Restore: stop the dashboard,
copy the backup over the database file, start again. One file contains
mentions *and* workspace state (subscriptions, triage, rules, logs, AI answers).

## Upgrades

```bash
git pull && pip install -e ".[web,mcp]"     # or: docker compose build && docker compose up -d
echowatch version
```

Schema changes are applied on first open and recorded in the database's `PRAGMA user_version`, so an
upgrade applies exactly the steps a file has not seen and a backup can be told apart from a newer one.
Read the [CHANGELOG](../CHANGELOG.md) before upgrading across a minor version; take a backup first.

**From 0.1.x (`listen_mvp`) to 0.2:** the package is now `echowatch` (`python -m echowatch.cli`,
MCP `echowatch-mcp`); the `listen` command still works. An existing `data/listen.db` keeps being used
automatically. Update MCP client configs from `python -m listen_mvp.mcp_server` to `echowatch-mcp`.

## Monitoring

- `GET /healthz` → 200 when the database opens read-only and answers; **503** with `{"status": "unavailable",
  "reason": …}` when it does not (Docker `HEALTHCHECK` and any uptime probe use it). The probe never
  creates or migrates anything.
- Every request is logged as one JSON line on stderr (`ECHOWATCH_LOG_FORMAT=text` for a terminal) with a
  `request_id` that is also returned as `X-Request-ID`; pass your proxy's id in and it is kept. Error pages
  show the id so a report can be matched to its log line. Background jobs (collection, AI snapshots) log
  their failures the same way.

### Audit trail integrity

Every audit entry is chained to the previous one by SHA-256. Check it, and anchor its head outside
the machine once a day so even a rewrite of the whole chain shows:

```cron
# verify the chain (exits 1 and cron mails you when an entry was edited or removed)
10 4 * * *  cd /srv/echowatch && .venv/bin/echowatch audit verify
# append today's head hash to a record you do not control from this host (a git repo, a ticket, e-mail)
15 4 * * *  cd /srv/echowatch && .venv/bin/echowatch audit head >> /mnt/offsite/echowatch-audit-heads.jsonl
```

### Sign-in and sessions

Signing out ends every session of that person on every device; a password change does the same.
The shared `ECHOWATCH_PASSWORD` login behaves the same way for everyone who uses it: changing the
password (and restarting) ends every shared session, and signing out of a shared session signs out
every shared-password session on every device.
Five failed sign-ins for an account from one address (or twenty from one address across accounts)
within 15 minutes lock sign-in for 15 minutes; failures from other addresses do not lock the person out; an admin can reset a forgotten password with `echowatch users set --email … --reset-password`.

### Service objectives (SLOs)

Two objectives, both measurable from what EchoWatch already records; put the probes in whatever you
use for uptime (Uptime Kuma, Grafana, cron + mail):

| Objective | Target | Measured from |
|---|---|---|
| Availability | 99.5 % of `GET /healthz` probes return 200 over 30 days | your probe, every minute |
| Collection success | ≥ 95 % of collection runs per day have no error | `collection_runs` (`echowatch sources` shows the run log; `SELECT COUNT(*) FILTER (WHERE error = '') * 1.0 / COUNT(*) FROM collection_runs WHERE started_at > date('now', '-1 day')`) |

Alert when either is missed for an hour, and when `/healthz` returns 503: the database is unreadable,
nothing is being collected, and alert rules are not being evaluated.

### Backup, restore and the drill

Backups that were never restored are hopes, not backups. Keep an **off-site** copy and rehearse:

- Off-site: `echowatch backup --to backups/echowatch-$(date +%F).db` (consistent online copy), then
  copy the file somewhere that does not share the host's fate (`rclone copy backups/ remote:echowatch/`,
  an object-storage bucket, another machine). Keep 14 daily copies.
- **Quarterly restore drill** (15 minutes): on a scratch machine, `pip install "echowatch[web]"`, copy
  the latest off-site backup to `data/echowatch.db`, run `echowatch stats` and `echowatch serve`, open
  the situation page and one brief. Record the date, the backup's age at the time (**RPO achieved**) and the
  minutes from "start" to "page open" (**RTO achieved**) in your own ops log. Targets to start with:
  RPO ≤ 24 h (nightly backup), RTO ≤ 30 min.
- Restore for real: stop the dashboard, copy the backup over the database file (remove any `-wal` /
  `-shm` files next to it first), start again. The schema version (`PRAGMA user_version`) tells you
  which release the file came from; a newer EchoWatch migrates it forward on first open, an older one
  must not open it.
- `GET /version` → version and caliber version.
- Dashboard **Data health** zone: per-source last successful store (fresh / stale / stalled).
- `ECHOWATCH_LLM_DEBUG=1` prints why LLM calls fall back.

## Capacity

SQLite with FTS5 comfortably holds millions of short mentions on one disk. Page builders load the
store into memory per request; for very large stores (≫ 1M mentions) run `serve` on a machine with
proportional RAM, prune old data, or shard by keeping one database per brand (`--db`).
