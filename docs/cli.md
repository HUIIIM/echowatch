# CLI reference

```
echowatch [--db PATH] [--configs DIR] <command> [options]
```

`listen` is a kept alias of `echowatch`; `python -m echowatch.cli` works identically.

| Global option | Default | Meaning |
|---|---|---|
| `--db PATH` | see [Configuration](configuration.md#database-location) | SQLite database |
| `--configs DIR` | `configs` | Directory of TOML source configs |

Exit codes: `0` success · `1` the command ran but something failed (a webhook, an integrity check) ·
`2` invalid input or a missing prerequisite (no database, no LLM key, bad arguments).

## serve

Run the web dashboard.

```bash
echowatch serve [--host 127.0.0.1] [--port 8321]
```

Use `--host 0.0.0.0` only inside a container or behind an authenticating proxy.

## collect

One collection round: every **enabled** source (switches on the Sources page) × every subscription's
search terms (any-of terms; else the must-have terms joined). Polite spacing between requests to the
same source; every run is logged (Sources page › Run log).

```bash
echowatch collect [--days 2]
```

Exit `2` with no subscriptions; `1` only if every run failed. The dashboard's built-in scheduler and
**Collect now** use the same path.

## import

Import mentions from a CSV export (Brandwatch, Meltwater, Talkwalker, Brand24, spreadsheets, or
EchoWatch's own CSV). Columns are recognized by name — title/headline, url/link, text/content,
author, date/published_at, source/domain, id. Re-importing adds nothing twice; unparseable dates stay
unknown.

```bash
echowatch import --csv export.csv [--source brandwatch]
```

## prune

Retention: delete mentions published (or, if undated, fetched) more than N days ago, with their
triage records and search-index rows.

```bash
echowatch prune --days 365
```

## fetch

Collect mentions from one source; dedupes and stores them.

```bash
echowatch fetch --source hn --keyword "Acme" [--days N]
```

`--days N` keeps only mentions published in the last N days. Output:
`fetched=… after_dedupe=… inserted=… skipped_dup=… db_total=…`.

## list · sources · stats

```bash
echowatch list [--source hn] [--limit 20]   # newest stored mentions
echowatch sources                            # code + config sources
echowatch stats                              # total stored mentions
```

## subs

Manage subscriptions (structured queries). Terms are comma separated.

```bash
echowatch subs add --name Acme --any "Acme, Acme AI" [--all "launch"] [--exclude "anvil"] [--sources "hn,bluesky"]
echowatch subs list
```

A subscription needs a name and at least one `--any` or `--all` term. Edit and delete from the
dashboard's **Subscriptions** page.

## settings

```bash
echowatch settings list
echowatch settings set auto_collect 1
echowatch settings set collect_interval_minutes 30
echowatch settings set retention_days 365
echowatch settings set display_tz Asia/Shanghai
```

The workspace settings the dashboard writes, for scripts and containers (headless setup). Values are
validated; anything else is refused with exit code `2`. Every change is audited (actor `cli`).

## alerts

Evaluate every enabled alert rule once (the same path as the dashboard's *Check and send now*).

```bash
echowatch alerts check [--dry-run] [--base-url http://host:8321]
```

`--dry-run` evaluates and logs without sending. `--base-url` adds a dashboard link to messages.
Prints one line per rule: `rule #id  scope  level  outcome  detail`. Exit code `1` if any delivery
failed. Schedule it with cron (e.g. every 15 minutes).

## ai-answers

Snapshot what the configured LLM says about a scope (three fixed questions).

```bash
echowatch ai-answers --scope "Acme" [--models "openai/gpt-4o-mini,anthropic/claude-haiku,google/gemini-flash"]
```

`--models` (or `ECHOWATCH_LLM_MODELS`) asks every listed model through the one configured
OpenAI-compatible endpoint — with a router such as OpenRouter, that is several answer engines in one
run.

Requires `ECHOWATCH_LLM_API_KEY`; without it, exits `2` and stores nothing. Re-running on the same
day adds nothing (one snapshot per scope, model, question and day).

## brief

Render a periodic brief into `briefs/` next to the database (listed on the **Briefs** page).

```bash
echowatch brief --keyword Acme [--period 7d] [--format html|md] [--out DIR]
```

## backup

Consistent online copy using SQLite's backup API — safe while the dashboard and collectors run.
Verifies the copy with `PRAGMA integrity_check`.

```bash
echowatch backup --to backups/echowatch-$(date +%F).db [--force]
```

Refuses to overwrite an existing file unless `--force`.

## version

```bash
echowatch version     # EchoWatch 1.0.0 (caliber 2026-10-22.1, db data/echowatch.db)
```

## echowatch-mcp

The MCP server: stdio by default; `echowatch-mcp --http [--host 127.0.0.1] [--port 8322]` serves
streamable HTTP at `/mcp` and refuses to start without `ECHOWATCH_MCP_TOKEN` (or `--token`).
See [MCP](mcp.md).

## audit

```bash
echowatch audit verify     # recompute the hash chain; exit 1 when an entry was edited or removed
echowatch audit head       # newest entry as JSON {"id", "at", "hash"}: anchor it outside this machine
```
