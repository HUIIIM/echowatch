# MCP reference

EchoWatch is MCP-first: everything the dashboard knows, an agent can ask for — and the triage inbox
is writable, so an agent can work it, not just read it.

## Connect

```bash
pip install "echowatch[mcp]"     # or: pip install -e ".[mcp]"
```

```json
{ "mcpServers": { "echowatch": { "command": "echowatch-mcp" } } }
```

Transport: **stdio** (default). Database: `ECHOWATCH_DB_PATH`, else the
[default location](configuration.md#database-location).
Docker: `docker run -i --rm -v "$PWD/data:/app/data" echowatch echowatch-mcp`.

**Streamable HTTP** (remote agents, Copilot Studio, Claude remote connectors):

```bash
ECHOWATCH_MCP_TOKEN=$(openssl rand -hex 24) echowatch-mcp --http --host 127.0.0.1 --port 8322
# endpoint: http://host:8322/mcp   header: Authorization: Bearer <token>   (or x-api-key: <token>)
# <token> = ECHOWATCH_MCP_TOKEN (shared, full access) or a person's API token (ew_..., per-person
# audit; a read-scoped token cannot change triage). With accounts, the shared token is optional.
```

Without a token the HTTP server refuses to start — an endpoint that exposes the whole archive is
never open by accident. Put TLS in front of it (reverse proxy) for anything beyond localhost.

All tools read the same query layer as the dashboard (mutes applied where noted). Every sentiment
value names its backend; nothing is invented when data is missing.

## Tools

### `situation`

The dashboard verdict for a scope.

| Arg | Type | Default | |
|---|---|---|---|
| `subscription` | string | `""` | Subscription name (case-insensitive) |
| `keyword` | string | `""` | Used when no subscription is given |
| `window` | `24h` \| `7d` \| `30d` | `24h` | |

Returns `scope, window, verdict (calm|watch|elevated|alert|na), mentions, negative_share,
volume_ratio, evidence_quality, reasons[], distance_to_next {next, volume_gap, negative_gap,
both_required}, top_stories[] {label, mentions, url}, muted_excluded, receipt {digest, short,
caliber, window_end, n}, caliber`. An unknown subscription returns `{error, subscriptions[]}`.

### `search_mentions`

Full-text search (FTS5, terms ANDed), newest first. Args: `keyword`, `limit` (50). Returns mentions
with `item_key, source, title, url, author, text (first 500 chars), published_at`.

### `sentiment_trend`

Daily series for a keyword. Args: `keyword`, `days` (14). Rows:
`{date, count, mean_score|null, sentiment: "scored"|"no_data", backend}`.

### `hot_events`

Volume-spike days. Args: `keyword` (optional), `limit` (10). Rows:
`{label, date, mentions, baseline, ratio_vs_baseline, sources, top_titles}`.

### `generate_brief`

A Markdown brief. Args: `keyword`, `period` (`7d`; e.g. `24h`, `30d`).

### `list_subscriptions`

`[{id, name, any_terms, all_terms, exclude_terms, sources}]`.

### `triage_mention`

Set a mention's handling state.

| Arg | | |
|---|---|---|
| `item_key` | required | `"<source>:<external_id>"` from search results |
| `status` | optional | `todo` \| `done` \| `ignored` \| `new` (`new` clears the record) |
| `tags` | optional | comma separated; empty leaves tags unchanged |
| `note` | optional | empty leaves the note unchanged |

Returns the stored record, or `{error}`.

## Prompts

Ready-made workflows every MCP client can list and run — each tells the agent which tools to call, in
what order, and the reporting rules (exact numbers, unknown stays unknown, cite item keys, include the
receipt):

| Prompt | Args | Does |
|---|---|---|
| `daily_digest` | `subscription` | Verdict, reasons, top stories with representative mentions, < 200 words |
| `alert_response` | `subscription` | Investigates an alert, marks mentions `todo`/`ignored`, drafts a holding statement |
| `competitive_benchmark` | `window` (7d) | Every subscription side by side, three cited observations |
| `weekly_report` | `keyword` | Executive summary + the 7-day brief |
| `triage_inbox` | `subscription` | Works through up to 30 mentions and reports counts per status |

Every `triage_mention` call is recorded in the audit log with actor `mcp`.

## Recommended agent loop

1. `situation(subscription="Acme")` — read `verdict`, `reasons`, `distance_to_next`.
2. If not calm: `search_mentions` on the top story labels.
3. `triage_mention(item_key, status="todo", tags="pr", note="…")` for what needs a human.
4. `generate_brief` for a written summary.

Alert webhooks (JSON format) include a `next_calls` list with exactly these calls pre-filled, so an
agent receiving an alert can start at step 1 without guessing.
