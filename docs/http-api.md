# HTTP API

Served by `echowatch serve` (default `http://127.0.0.1:8321`). Integrations use the **REST API v1**
below. The older JSON page endpoints and form actions are what the dashboard itself uses.

**Authentication.** With no accounts and no `ECHOWATCH_PASSWORD`, the install is in single-user open
mode and needs no sign-in, so bind it to localhost. Once the first account exists (or a shared password
is set), everything except `/healthz`, `/version`, `/login`, `/static/`, `/api/docs` and
`/api/v1/openapi.json` requires a session cookie or a personal API token:

- pages redirect to `/login`;
- API calls get `401` with a JSON error;
- calls without the required role get `403`.

See [Configuration › People and roles](configuration.md#people-and-roles) and
[SECURITY.md](../SECURITY.md).

## REST API v1

Reference: `/api/docs` on any running instance. Machine-readable: `/api/v1/openapi.json`
(OpenAPI 3.1).

```bash
curl -H "Authorization: Bearer ew_..." "http://127.0.0.1:8321/api/v1/situation?subscription=Acme&window=24h"
```

| Method | Path | Role | What |
|---|---|---|---|
| GET | `/api/v1/me` | viewer | Caller, role, token, version |
| GET | `/api/v1/situation` | viewer | Verdict, reasons, distance to next level, receipt, top stories (`subscription`, `window`) |
| GET | `/api/v1/mentions` | viewer | Paged mentions with sentiment and triage (`q`, `subscription`, `source`, `sentiment`, `status`, `window`, `page`, `per_page` ≤ 200) |
| PATCH | `/api/v1/mentions/{key}` | editor | Triage: `{"status", "tags", "note"}` |
| GET / POST | `/api/v1/subscriptions` | viewer / editor | List / create |
| PUT / DELETE | `/api/v1/subscriptions/{id}` | editor | Replace / delete |
| GET | `/api/v1/alerts/levels` | viewer | Watch board (24h level per scope) |
| GET / POST | `/api/v1/alerts/rules` | viewer / editor | List (secrets never returned) / create (channel detected from destination) |
| DELETE | `/api/v1/alerts/rules/{id}` | editor | Delete |
| POST | `/api/v1/alerts/rules/{id}/test` | editor | Send a marked test digest now |
| GET | `/api/v1/alerts/log` | viewer | Evaluation and delivery outcomes |
| GET | `/api/v1/sources` | viewer | Source freshness and totals |
| GET | `/api/v1/audit` | admin | Audit log (names every person and what they changed) |
| GET | `/api/v1/users` | admin | People and roles |

Conventions:
- Times are ISO-8601 UTC.
- Lists come back as `{"data", "page", "per_page", "total"}`.
- Errors come back as `{"error": {"code", "message"}}` with `400`, `401`, `403`, `404`, `405`, `409` or `413`.
- Mentions are addressed by item key, `"<source>:<external_id>"`.
- Every write is audited under the token owner's email, e.g. `ops@acme.com (token)`.
- Cross-site writes are rejected: the request's Origin or Referer must match the host.

## Operational

| Method | Path | Returns |
|---|---|---|
| GET | `/healthz` | `{"status": "ok", "items": N}` — the database opens and answers a query. Used by the Docker `HEALTHCHECK`. |
| GET | `/version` | `{"name", "version", "caliber"}` |

## JSON

| Method | Path | Query | Returns |
|---|---|---|---|
| GET | `/api/overview` | — | Totals, last 24h, source mix, SVG charts, sentiment distribution (lexicon, labeled), hot events, latest mentions |
| GET | `/api/mentions` | `q`, `limit` (50) | Mentions, or FTS5 hits with snippets when `q` is set |
| GET | `/api/events` | — | Spike events and charts |
| GET | `/api/briefs` | — | Generated brief files |
| GET | `/api/settings` | — | App, store and schedule information |
| GET | `/api/receipt` | `window` (`7d`), `sub` (subscription id) | Verdict, evidence quality, reasons, distance to next level, **receipt** |

Example:

```bash
curl -s 'http://127.0.0.1:8321/api/receipt?window=24h&sub=1'
```

```json
{
  "scope": "Acme", "window": "24h", "verdict": "watch", "evidence_quality": 53,
  "receipt": {"digest": "5210…", "short": "521020032f1b", "caliber": "2026-10-22.1",
              "window_end": "2026-10-22T00:15:00+00:00", "n": 35},
  "distance_to_next": {"next": "elevated", "volume_gap": 4, "negative_gap": 6, "both_required": false},
  "reasons": [{"key": "r_neg", "text": "Negative share 20% (threshold 20%)."}]
}
```

## Session and backup

| Method | Path | |
|---|---|---|
| GET / POST | `/login` | Sign-in form / `password`, `next` → `303` with an HttpOnly session cookie (12h) |
| POST | `/logout` | Clears the session |
| GET | `/backup.db` | A consistent online SQLite snapshot (mentions + workspace) as a download; audited |

## CSV export

`GET /mentions.csv` with the mentions page's filters: `q, src, pol (pos|neu|neg), window
(24h|7d|30d), sub, status (new|todo|done|ignored|all)`. Columns: `item_key, published_at, source,
author, title, url, sentiment_score, sentiment, sentiment_caliber, triage_status, tags, note`.
UTF-8 with BOM (opens cleanly in Excel).

## HTML pages

`/`, `/mentions`, `/events`, `/compare`, `/ai`, `/alerts`, `/subscriptions`, `/briefs`, `/settings`.
Any page accepts `lang=en`. See the [User guide](user-guide.md).

## Form actions (POST)

`application/x-www-form-urlencoded`; each responds `303 See Other` back to a same-site page with a
`msg` parameter (post/redirect/get).

| Path | Fields |
|---|---|
| `/subscriptions/save` | `id?`, `name`, `any_terms`, `all_terms`, `exclude_terms`, `src_<name>` checkboxes |
| `/subscriptions/delete` | `id` |
| `/triage` | `key`, `status?`, `tags?`, `note?`, `back?` |
| `/triage/bulk` | `status`, `k_<n>` = item keys, `back?` |
| `/mutes/add` · `/mutes/delete` | `kind` (author\|term), `value` · `id` |
| `/alerts/rules/save` · `/alerts/rules/delete` | `subscription_id?`, `min_level`, `webhook_url`, `payload_format`, `quiet_start`, `quiet_end`, `tz_offset_hours`, `weekend_mute` · `id` |
| `/alerts/check` | — |
| `/annotations/add` · `/annotations/delete` | `day` (YYYY-MM-DD), `label`, `back?` · `id` |
| `/sources/toggle` | `name`, `enabled` (1\|0) |
| `/sources/collect` | — (starts a background collection round) |
| `/sources/schedule` | `auto_collect` (1), `collect_interval_minutes` (5–1440), `retention_days` |
| `/import` | `csv` (text, ≤ 10 MB), `source`, `filename` |
| `/ai/run` | `scope` (needs an LLM key; runs in the background) |
| `/briefs/generate` | `keyword`, `period`, `format` (html\|md) |
| `/retention/prune` | `days` |

Guards: a request whose `Origin`/`Referer` names another host gets `403`; `back` is honored only as
a same-site path; bodies over 64 KB (10 MB for `/import`) get `413`; webhook URLs must be http(s).
Every action is written to the audit log (actor `dashboard`; bulky and free-text fields excluded).
Responses carry `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and
`Referrer-Policy: same-origin`.

## Alert webhook payload

`payload_format=json`:

```json
{
  "source": "echowatch", "level": "elevated", "scope": "Acme", "window": "24h",
  "mentions": 42, "volume_ratio": 2.6, "negative_share": 0.19, "evidence_quality": 71,
  "reasons": ["Volume is 2.6× baseline (threshold 2.0×)."],
  "top_stories": [{"label": "…", "mentions": 9, "negative_share": 0.33, "url": "https://…"}],
  "headline": "[EchoWatch] 升温 / Elevated · Acme · 42 mentions/24h · 2.6x baseline · 19% negative",
  "caliber": "sentiment = lexicon baseline estimate",
  "next_calls": [{"tool": "situation", "args": {"subscription": "Acme", "window": "24h"}}, "…"]
}
```

Other channels carry the same digest in each vendor's shape:

| `payload_format` | Body |
|---|---|
| `slack` | `{"text": "*headline*\n• reasons…\n1. <url\|story> (n mentions)…"}` |
| `feishu` | `{"msg_type": "text", "content": {"text": "…"}}` (+ `timestamp`, `sign` with a secret) |
| `dingtalk` | `{"msgtype": "markdown", "markdown": {"title": "…", "text": "…"}}` (signed URL with a secret) |
| `wecom` | `{"msgtype": "markdown", "markdown": {"content": "…"}}` |
| `email` | Subject = headline, plain-text body = the markdown digest |

A test send (`POST /alerts/rules/test`, form field `id`) uses the same shapes with `"test": true`
(JSON) or `[EchoWatch TEST]` in the headline.

## Briefs

`GET /briefs/file/{name}` returns a generated brief (inline; add `?download=1` to download). Only
plain file names ending in `.md` or `.html` from the briefs folder are served.
