# Configuration

EchoWatch is configured with environment variables (copy [`.env.example`](../.env.example) to
`.env`; Docker Compose loads it automatically) and, for sources, TOML files in `configs/`. Nothing
needs to be configured to start: every source works without a key and analysis falls back to the
lexicon baseline.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `ECHOWATCH_DB_PATH` | see below | SQLite database file (mentions *and* workspace state) |
| `ECHOWATCH_LLM_API_KEY` | — | Enables the LLM backend (sentiment in briefs/MCP, AI answer snapshots). Never logged. |
| `ECHOWATCH_LLM_BASE_URL` | `https://api.openai.com/v1` | Any OpenAI-compatible chat-completions endpoint (OpenAI, Gemini's OpenAI endpoint, a local server, …) |
| `ECHOWATCH_LLM_MODEL` | `gpt-4o-mini` | Model id; stored with every AI answer snapshot |
| `ECHOWATCH_LLM_TIMEOUT` | `30` | Seconds per LLM call |
| `ECHOWATCH_LLM_DEBUG` | — | `1` prints why an LLM call failed (error class and message, never the key) to stderr |
| `ECHOWATCH_LLM_MODELS` | — | Comma-separated model ids for AI answer snapshots (several engines behind one router) |
| `ECHOWATCH_CHROME_PATH` | auto-detect | Chromium/Chrome binary for the `render` extra (JS-heavy pages) |
| `ECHOWATCH_PASSWORD` | — | Shared password sign-in (acts as admin). With accounts, a break-glass login next to personal accounts — see [People and roles](#people-and-roles) |
| `ECHOWATCH_NEW_PASSWORD` | — | Password for `echowatch users add` / `--reset-password` without a prompt (scripts) |
| `ECHOWATCH_SESSION_SECRET` | generated | Cookie signing key; default is generated once and stored in the workspace |
| `ECHOWATCH_MCP_TOKEN` | — | Required for `echowatch-mcp --http` (Bearer or `x-api-key`) |
| `ECHOWATCH_TZ` | `UTC` | Default display time zone (IANA name, e.g. `Asia/Shanghai`); the Settings page overrides it. Storage, exports and APIs stay UTC. |
| `ECHOWATCH_SANDBOX_DISK_MB` | `256` | Sandbox demo only: disk the visitors' private copies may use together; the copy cap shrinks to fit (see [Operations](operations.md#public-demo)) |
| `ECHOWATCH_DEMO` | — | `1` turns the dashboard into a public read-only showcase: writes refused, authors pseudonymized, `/backup.db` and raw `/api/*` closed, 120 requests/min per client. See [Operations](operations.md#public-demo). |
| `ECHOWATCH_SMTP_HOST` | — | SMTP server for **email** alert rules |
| `ECHOWATCH_SMTP_PORT` | `587` (`465` with `ssl`) | SMTP port |
| `ECHOWATCH_SMTP_TLS` | `starttls` | `starttls`, `ssl` or `none` |
| `ECHOWATCH_SMTP_USER` / `ECHOWATCH_SMTP_PASSWORD` | — | SMTP login (omit both for an open relay) |
| `ECHOWATCH_SMTP_FROM` | the user | Sender address |
| `ECHOWATCH_ALLOWED_HOSTS` | loopback names + the bind address | Extra `Host` names the dashboard answers to while sign-in is off (e.g. `echo.internal`). Any other Host gets 400: a page on another site that rebinds its DNS name to your machine cannot reach the workspace. Not needed once an account or `ECHOWATCH_PASSWORD` exists, or in demo mode. |
| `ECHOWATCH_ALLOW_OPEN_BIND` | — | `1` lets `echowatch serve` listen on a non-loopback address with sign-in off (a trusted network). Otherwise it refuses, because anyone reaching the port could read and change the workspace. The Docker image sets it: the container boundary is the isolation, and `docker-compose.yml` publishes the port on `127.0.0.1` only. |
| `ECHOWATCH_ALLOW_PRIVATE_URLS` | — | `1` allows webhooks and sources on private, loopback or link-local addresses (a Mattermost on the LAN, a feed on an intranet). Off by default: every outbound fetch (webhooks, feeds, config sources, seed pages, live search) refuses such targets and re-checks every redirect, so a pasted URL can never turn the collector into a proxy to your network or a cloud metadata service. |
| `ECHOWATCH_PROXY_HOPS` | `1` | Reverse proxies in front of the dashboard. Rate limits (demo, sandbox live search) key on the `X-Forwarded-For` entry that many hops from the right — the one your proxy appended, not what the client typed. `0` keys on the socket peer (no proxy). |
| `ECHOWATCH_LLM_DAILY_CALLS` | `500` | Hard cap on LLM calls per process per UTC day; past it analysis falls back to the lexicon baseline (labeled). `0` removes the cap. |
| `ECHOWATCH_LLM_MAX_TOKENS` | `800` | `max_tokens` sent with every LLM call. `0` omits it. |
| `ECHOWATCH_LOG_LEVEL` / `ECHOWATCH_LOG_FORMAT` | `INFO` / `json` | Structured logs on stderr: one JSON object per line with `request_id`, method, path, status and duration; `text` for a terminal. Send `X-Request-ID` from your proxy to correlate; every response echoes it. |

### Database location

In priority order:

1. `ECHOWATCH_DB_PATH`
2. `data/listen.db` **if it already exists** — the pre-0.2 default, kept so an upgrade never starts an
   empty store next to your real data
3. `data/echowatch.db`

Relative paths resolve against the working directory. The Docker image sets
`ECHOWATCH_DB_PATH=/app/data/echowatch.db` (the `data/` volume). Every CLI command also accepts
`--db PATH`.

One file holds everything: collected mentions (`items`, `items_fts`) and the workspace
(`subscriptions`, `mutes`, `triage`, `alert_rules`, `alert_log`, `annotations`, `ai_answers`).
Back it up with [`echowatch backup`](cli.md#backup).

## LLM backend

Any OpenAI-compatible endpoint works. Examples:

```bash
# OpenAI
ECHOWATCH_LLM_API_KEY=sk-...
ECHOWATCH_LLM_MODEL=gpt-4o-mini

# Google Gemini (OpenAI-compatible endpoint; verified in CI, see docs/evidence/llm-live-proof-2026-10-14.md)
ECHOWATCH_LLM_API_KEY=...
ECHOWATCH_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
ECHOWATCH_LLM_MODEL=gemini-3.8-flash

# A local OpenAI-compatible server
ECHOWATCH_LLM_BASE_URL=http://127.0.0.1:8000/v1
ECHOWATCH_LLM_API_KEY=local
ECHOWATCH_LLM_MODEL=your-model
```

What uses it: LLM sentiment in briefs and the `sentiment_trend` MCP tool, and `echowatch ai-answers`.
What never uses it: the dashboard's live pages and alerts (lexicon baseline, labeled), so a page view
never costs a model call. Any failure (no key, network, rate limit, bad reply) falls back to the
lexicon baseline and the result says so.

## Sources

| Source | Kind | Keyword handling |
|---|---|---|
| `hn` | code | Hacker News search (Algolia API) |
| `gdelt` | code | GDELT DOC API full-text search |
| `rss` | code | Default public feeds, filtered by keyword substring |
| `reddit` | code | Reddit search via RSS |
| `bluesky` | code | Bluesky public search |
| `web` | code | Fetch one page (headless render with the `render` extra) |
| `google-news` | config | Google News search (RSS) |
| `google-news-zh` | config | Google News search, Chinese edition (RSS); used by live search for CJK words |
| `gdelt-news` | config | GDELT DOC API (JSON) |
| `mastodon` | config | Public hashtag timeline on mastodon.social (single-word keywords) |
| `lemmy` | config | Lemmy (lemmy.world) post search |
| `stackoverflow` | config | Stack Exchange API (300 requests/day per IP) |
| `arxiv` | config | arXiv papers (Atom API) |
| `github-issues` | config | GitHub issue/PR search (10/min unauthenticated; not yet verified live) |
| `techcrunch`, `npr-text` | config | Shipped feed/page examples |

Enabled for `collect`, **Collect now** and the built-in scheduler by default: `hn`, `bluesky`,
`google-news`, `reddit`, `gdelt-news`, `lemmy`. Switch any source on or off on the **Sources** page.
Platforms without a free search API (X, Instagram, TikTok, LinkedIn, …) are listed there as blind
spots — import their official CSV exports instead.

`echowatch sources` lists everything available, including your own config sources. Add a source
without code: copy a template from `configs/templates/` (RSS, JSON API, GDELT) into `configs/`,
edit the URL and field mapping — full format in [configs/README.md](../configs/README.md). Use
`--configs DIR` to point at another directory.

## Dashboard

`echowatch serve --host 127.0.0.1 --port 8321`. Set `ECHOWATCH_PASSWORD` to require sign-in
(12-hour HttpOnly session cookie); without it, keep the default localhost bind or put it behind an
authenticating reverse proxy — `serve` warns when you bind elsewhere without a password. See
[SECURITY.md](../SECURITY.md) and [Operations](operations.md#exposing-the-dashboard).

Workspace settings changed in the dashboard (stored in the database, not in `.env`): source switches,
auto-collect on/off and interval, retention days, display time zone.

## People and roles

| Role | Can |
|---|---|
| **viewer** | read every page, export CSV, call GET endpoints, create read-only API tokens |
| **editor** | everything a viewer can, plus every workspace change (subscriptions, triage, mutes, alert rules, sources, briefs, AI answers) |
| **admin** | everything, plus people, full database backups, retention purges and other people's tokens |

- **Open mode.** A fresh install has no accounts and is in single-user open mode, so keep it on `127.0.0.1`.
- **First account.** Create it in **Settings → People & roles** or with `echowatch users add --email you@acme.com`. The first account is always an admin, and from then on the dashboard requires sign-in (email and password, 12-hour sessions).
- **Passwords.** They are stored as salted scrypt hashes. Disabling a person ends their sessions and tokens immediately. The last active admin cannot be demoted or disabled.
- **API tokens** (Settings → API tokens, or `echowatch tokens create`):
  - a token belongs to a person and is shown once;
  - only its SHA-256 is stored;
  - `read` scope caps it at viewer; `write` scope gets its owner's role;
  - tokens work for the REST API, the dashboard and `echowatch-mcp --http`.
- **`ECHOWATCH_PASSWORD`** still works next to accounts as a shared break-glass admin login: leave the email field empty. It is audited as `shared-password`.

## Alerts

Rules are workspace data (dashboard **Alerts** page), not configuration: scope, minimum level,
destination, channel, optional signing secret, quiet hours (local hour 0–23 with a UTC offset;
windows may cross midnight), weekend mute.

| Channel | Destination | Notes |
|---|---|---|
| Webhook JSON | any `https://` URL | Agent-ready payload with `next_calls` |
| Slack | `https://hooks.slack.com/services/…` | Incoming webhook |
| Feishu / Lark (飞书) | `https://open.feishu.cn/open-apis/bot/v2/hook/…` | Custom bot; paste its signing secret if signature verification is on |
| DingTalk (钉钉) | `https://oapi.dingtalk.com/robot/send?access_token=…` | Custom robot; signing secret (`SEC…`) supported. With keyword security, use the keyword `EchoWatch` (every message title contains it) |
| WeCom (企业微信) | `https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…` | Group robot, markdown |
| Email | `mailto:ops@example.com,cto@example.com` | Needs `ECHOWATCH_SMTP_*` |

Leave the channel on **Detect from destination** and EchoWatch picks it from the URL. Feishu,
DingTalk and WeCom answer HTTP 200 even when they reject a message; EchoWatch reads their error code,
so `delivered` always means the message landed. Press **Send test** next to a rule to check the
channel immediately (logged as `test_ok` / `test_failed`, never counted for dedupe).

Signing secrets are stored in the workspace database, never rendered back to the page and never
written to the audit log. With auto-collect on, alerts are evaluated after every collection round;
otherwise run `echowatch alerts check` on a schedule.
