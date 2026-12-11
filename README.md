# EchoWatch

Self-hosted media and brand monitoring for communications, risk and product teams, with a programmatic
interface (MCP) for AI agents.

| | |
|---|---|
| Status | v1.0.0 — first public release. Verified end-to-end on real data; CI runs lint, type check, tests (Python 3.11–3.13), Docker build, secret scan, CodeQL and a contrast gate |
| Deployment | Self-hosted: Docker or Python 3.11+, one SQLite file, no external account required |
| Live demo | [demo.vertciti.com](https://demo.vertciti.com) — hands-on sandbox, no sign-in; your changes are private to you and reset when idle |
| Interfaces | Web dashboard · CLI · JSON API (v1, bearer tokens) · MCP server |
| Licence | MIT ([LICENSE](LICENSE)) · third-party notices in [NOTICE](NOTICE) |
| Languages | English · [简体中文](README.zh-CN.md) — dashboard in both |
| Contact | Vulnerabilities: [SECURITY.md](SECURITY.md) · Product: [vertciti.com](https://vertciti.com) |

![EchoWatch sandbox at demo.vertciti.com: situation page with the demo tour and sandbox banner](https://vertciti.com/assets/site/screens/echowatch-sandbox.86a2fee9.png)

## Overview

EchoWatch collects public mentions of the brands and topics you define from 15 keyless sources, stores
them in one SQLite file on your own infrastructure, and opens with a **verdict** — calm, watch, elevated,
alert, or *insufficient data* — rather than a chart to interpret. Each verdict can be traced to every
input it used.

- **Decision first, evidence second.** Every page leads with a verdict, then shows the reasons.
- **Labelled numbers.** Every figure is tagged *measured*, *estimated* or *pending*; unknown values render
  as "—", never 0. Evidence quality is scored separately from severity.
- **Auditable.** Each verdict carries a reproducible receipt (SHA-256 of its inputs and thresholds).
- **Agent-ready.** Seven MCP tools — search, trends, events, briefs, the verdict and the triage inbox — so
  an agent can act on the data, not only read it.

Quick links: [Quick start](#quick-start) · [Capabilities](#capabilities) · [Documentation](docs/README.md) ·
[MCP](docs/mcp.md) · [Changelog](CHANGELOG.md)

## Capabilities

| Area | Capability |
|---|---|
| **Collect** | 15 sources, no API keys: Hacker News, Google News, GDELT, Reddit, Bluesky, Mastodon, Lemmy, Stack Overflow, arXiv, GitHub, RSS/Atom and more. Add any RSS / JSON API / HTML list source with one TOML file. Built-in scheduler, per-source switches, run log, CSV import from other tools, and a declared list of blind spots. |
| **Store** | One SQLite file. Content-hash dedupe at storage (plus an author-repeat check); similarity is used to cluster stories. Re-runs never double-store. FTS5 full-text search. |
| **Understand** | Situation verdict with evidence quality and distance to the next level; story clustering; volume-spike detection against a baseline that ignores newly connected sources; lexicon sentiment with a pluggable, always-labeled LLM backend; source × sentiment cross-analysis. |
| **Act** | Triage inbox (status, tags, notes, bulk), global mutes, timeline annotations, CSV export. |
| **Watch** | Subscriptions built with a structured query builder (any-of / must-have / exclude / sources) and a live 7-day preview. Share of voice across subscriptions. |
| **Govern** | Optional sign-in, audit log (dashboard / CLI / agent), retention policy, one-click backup, security headers, CSRF guard. |
| **Alert** | Graded alerts (level = the verdict), 12-hour dedupe with immediate escalation, quiet hours, weekend mute, JSON or Slack webhooks, and a log that also records *why nothing was sent*. |
| **AI visibility** | Daily snapshots of what LLMs say about you (several models in one run), your rank among recommended alternatives, AI recommendation share across brands, and the perception gap versus what people actually say. |
| **Deliver** | Web dashboard (bilingual, light/dark, mobile, printable one-pager), periodic briefs (Markdown + HTML with SVG charts), JSON API, MCP server. |

## Quick start

```bash
# Docker (dashboard on http://localhost:8321)
docker compose up -d
docker compose run --rm cli fetch --source hn --keyword "your brand"

# Or from source (Python 3.11+)
git clone https://github.com/HUIIIM/echowatch && cd echowatch
pip install -e ".[web,mcp]"
echowatch fetch --source hn --keyword "your brand"
echowatch subs add --name "Your brand" --any "your brand, yourbrand.com"
echowatch serve            # http://127.0.0.1:8321  (?lang=en for English)
```

Next steps: [Getting started](docs/getting-started.md) · [User guide](docs/user-guide.md) ·
[Operations](docs/operations.md) (cron, backups, upgrades).

## Agent interface (MCP)

```json
{ "mcpServers": { "echowatch": { "command": "echowatch-mcp" } } }
```

| Tool | What it does |
|---|---|
| `situation` | Verdict for a subscription or keyword: reasons, evidence quality, distance to the next level, top stories, receipt |
| `search_mentions` | Full-text search over stored mentions (results carry `item_key`) |
| `sentiment_trend` | Daily counts and mean sentiment, backend labeled |
| `hot_events` | Volume-spike days |
| `generate_brief` | A ready-to-read Markdown brief |
| `list_subscriptions` | The operator's structured queries |
| `triage_mention` | Set a mention's status, tags and note |

Plus five ready-made prompts (daily digest, alert response, competitive benchmark, weekly report,
triage inbox) and a token-gated streamable-HTTP transport for remote agents
(`echowatch-mcp --http`). Full reference: [docs/mcp.md](docs/mcp.md).

## Documentation

| | |
|---|---|
| [Getting started](docs/getting-started.md) | Install, first fetch, first subscription, first alert |
| [User guide](docs/user-guide.md) · [中文](docs/zh/user-guide.md) | Every page of the dashboard |
| [Concepts](docs/concepts.md) | Verdict, evidence quality, calibers, baseline, receipts — the glossary |
| [Configuration](docs/configuration.md) | Environment variables, database, LLM backend, source configs |
| [CLI](docs/cli.md) · [MCP](docs/mcp.md) · [HTTP API](docs/http-api.md) | Interface references |
| [Architecture](docs/architecture.md) | Modules, data flow, storage schema |
| [Operations](docs/operations.md) | Deployment, scheduling, backups, upgrades, monitoring |
| [FAQ](docs/faq.md) | Common questions |
| [Market analysis](docs/research/market-analysis-2026-10-22.md) | Market size, pricing tiers, competitors, where EchoWatch wins |
| [Design rationale](docs/design/design-dna-and-enterprise-gap-2026-10-21.md) | Design DNA, enterprise gap analysis, original designs |

## Status and limitations

`v1.0.0` — first public release, under the MIT licence. Verified end-to-end on real data; automated test suite; CI runs lint, type checks, tests on Python 3.11–3.13, a Docker build, secret scanning and CodeQL.
type check, tests on Python 3.11–3.13, a Docker build, a gitleaks secret scan and a WCAG contrast gate
(CodeQL runs while the repository is public). The LLM backend is verified by a manual CI proof run
([evidence](docs/evidence/llm-live-proof-2026-10-14.md)); without a key, analysis falls back to the
lexicon baseline and says so.

Known limitations, stated plainly: full-text search uses SQLite FTS5, whose default tokenizer is
built for space-separated languages (Chinese sources would need a dedicated tokenizer first); people
sign in with email and password (roles viewer / editor / admin) — there is no built-in SSO yet, so
put it behind an SSO proxy if you need one ([Security](SECURITY.md)); X, Instagram, TikTok and LinkedIn have no free
search API and are declared blind spots (import their CSV exports instead); the Docker image is built in CI on every change and will be
published to GHCR from release tags once the first tag is cut (none yet — build it locally with `docker compose build`).

## Security and contributing

Security controls: optional sign-in with viewer / editor / admin roles, an audit log of dashboard, CLI and
agent actions, a retention policy, CSRF protection and security headers; stored data stays on the host; outbound
traffic is limited to collection requests to the sources you enable and any LLM backend or webhook you configure. Report vulnerabilities privately ([SECURITY.md](SECURITY.md)).

Issues and pull requests are welcome — read [CONTRIBUTING.md](CONTRIBUTING.md) first. Please report
vulnerabilities privately ([SECURITY.md](SECURITY.md)). This project follows a
[Code of Conduct](CODE_OF_CONDUCT.md).

## License

MIT — see [LICENSE](LICENSE). Third-party notices: [NOTICE](NOTICE).

---

Built by vertciti — N=1 personal AI infrastructure.

---

Jiahui Miao — Participates in 3GPP working on 6G core network standards; founder of [vertciti](https://vertciti.com/en/answers/vertciti/), building N=1 personal AI infrastructure.
