# Architecture

EchoWatch is a single-host Python application: one process per interface (CLI, dashboard, MCP
server) over one SQLite file. No queue, no service mesh, no external database — by design, so a
self-hoster can run, back up and audit the whole system.

```
             sources (HN, GDELT, RSS, Reddit, Bluesky, config sources, rendered pages)
                                   │  collectors/  (fetch(keyword, since) -> [Item])
                                   ▼
                        dedupe.py  (content hash + similarity)
                                   │
                                   ▼
 ┌──────────────────────── SQLite (one file) ─────────────────────────┐
 │ items · items_fts (FTS5)          ← store.py, search.py            │
 │ subscriptions · mutes · triage · alert_rules · alert_log ·          │
 │ annotations · settings · source_settings · collection_runs ·        │
 │ audit_log                         ← workspace.py                   │
 │ ai_answers                        ← ai_answers.py                  │
 └────────────────────────────────────────────────────────────────────┘
                                   │
                 analysis/ (sentiment · llm · cluster · spike · cross)
                                   │
                 web/views.py  ── the situation model (verdict, evidence quality,
                                   │                   baseline, receipt, distance)
        ┌──────────────────┬───────┴──────────┬─────────────────┬──────────────┐
        ▼                  ▼                  ▼                 ▼              ▼
   web/ (dashboard,   mcp_server.py      alerting.py       report/weekly   cli.py
   JSON API, CSV,     (7 tools, stdio)   (graded alerts,   (briefs, MD +   (echowatch …)
   form actions)                          webhooks)         HTML + SVG)
```

## Modules (`src/echowatch/`)

| Module | Responsibility |
|---|---|
| `collectors/` | One module per code source; `from_config.py` builds sources from TOML (rss, json_api, html_list). |
| `collect.py` | Collection runner shared by CLI, dashboard and the built-in `AutoScheduler`; per-source switches, polite spacing, run log, blind-spot list. |
| `importer.py` | CSV import with column recognition (vendor exports). |
| `dedupe.py` | Normalization, content hash, similarity. |
| `store.py` | `items` table: insert (hash-unique), fetch, per-source stats. |
| `search.py` | FTS5 index and queries. |
| `workspace.py` | Operator state: subscriptions, mutes, triage, alert rules and log, annotations, settings, source switches, collection runs, audit log, retention. |
| `analysis/` | Lexicon sentiment, LLM layer (labeled degradation), clustering, spikes, cross-analysis. |
| `web/views.py` | The situation model — every verdict, everywhere, comes from here. |
| `web/pages.py` · `web/actions.py` · `web/app.py` | Page context builders (framework-free) · form actions · FastAPI binding. |
| `alerting.py` | Rule evaluation, dedupe/escalation, quiet hours, payloads, delivery log. |
| `ai_answers.py` | LLM answer snapshots and their analysis. |
| `report/weekly.py` · `charts.py` | Briefs; server-rendered SVG charts (no JavaScript). |
| `mcp_server.py` | Transport-free tool functions, prompt library, MCP SDK wiring (stdio, token-gated streamable HTTP). |
| `cli.py` | The `echowatch` command. |

## Design invariants

1. **One caliber.** Dashboard, CSV, alerts and MCP share one filter path (mutes included) and one
   situation model. There is no second set of alert thresholds.
2. **Unknown stays unknown.** Missing data is `None` → "—", never 0; an empty window has no ratio;
   a day without mentions breaks the sentiment line.
3. **Labeled degradation.** Every sentiment value names its backend; LLM failure falls back to the
   lexicon with that label.
4. **Framework-free core.** Page builders and actions are plain functions; FastAPI/Jinja2 are an
   optional install (`web` extra). The core package has zero dependencies.
5. **Reproducible verdicts.** Receipts digest exactly the inputs a verdict used, plus the caliber
   version.
6. **Separation of record and opinion.** Model answers (`ai_answers`) never mix into mentions.

## Request lifecycle (dashboard)

Optional sign-in middleware (`ECHOWATCH_PASSWORD`) runs first. `GET /` → `pages.overview_page(db, window, sub)` → load items (mutes applied) → scope →
`views.situation()` → context → Jinja2 template → HTML. Writes: `POST /triage` → same-origin check →
`actions.triage()` → `Workspace.set_triage()` → audit entry → `303` back. `echowatch serve` also
starts the `AutoScheduler` thread (idle until switched on).

## Storage schema

`items(id, source, external_id, content_hash UNIQUE, title, url, author, text, published_at,
fetched_at, raw_json)` · `items_fts` (FTS5 over title/text) · `subscriptions(id, name UNIQUE,
any_terms, all_terms, exclude_terms, sources, …)` · `mutes(kind, value UNIQUE)` ·
`triage(item_key PK, status, tags, note, updated_at)` · `alert_rules(…)` · `alert_log(…)` ·
`annotations(day, label)` · `settings(key, value)` · `source_settings(name, enabled)` ·
`collection_runs(source, keyword, fetched, inserted, error, started_at, finished_at)` ·
`audit_log(at, actor, action, detail)` · `ai_answers(scope, model, prompt_key, question, answer, day,
UNIQUE(scope, model, prompt_key, day))`. Tables are created on first use (`CREATE TABLE IF NOT
EXISTS`); all schema changes so far are additive.
