# EchoWatch — product one-pager

> Status: v1.0.0 — first public release · Version: 1.0.0 (`echowatch.__version__`) · Updated: 2026-11-30
> Part of [vertciti](https://vertciti.com).

## In one sentence
A communications, risk or product team runs EchoWatch on its own machine to watch what the public internet
says about its brand and competitors, and gets a verdict (calm, watch, elevated, alert, or *insufficient
data*) with the evidence behind it, instead of a chart to interpret. AI agents get the same data through MCP.

## The problem
- **Pain:** a negative story spreads across Hacker News, Reddit, Bluesky and the news in hours. The first
  question is always "do we need to act on this now?", and a volume curve does not answer it: two people
  read the same chart differently, and nobody can say afterwards which evidence a call was based on.
- **What people do today:**
  - hosted listening suites (Brandwatch, Meltwater, Talkwalker): enterprise prices, data on the vendor's
    servers, a black-box verdict;
  - Google Alerts plus manual search: news only, no baseline and no dedupe, so there is no way to tell
    whether this time is unusual;
  - in-house scripts: nobody owns the thresholds, the dedupe or the evidence quality.

## Who it is for
- **Primary:** a small comms, risk or product team (1–10 people) that wants monitoring on its own
  infrastructure; an AI agent that needs listening data as a tool (MCP); privacy-sensitive teams.
- **Not for:**
  - teams that need closed platforms (X/Twitter, WeChat, Weibo, Xiaohongshu, TikTok, LinkedIn):
    EchoWatch collects only keyless public sources and lists these as blind spots;
  - sentiment research needing publication-grade accuracy (see Limits);
  - monitoring a specific private individual: that is surveillance, not brand monitoring.

## How to use it (three steps)
1. **Install:** `docker compose up -d` (or `pip install -e ".[web,mcp]"`), dashboard on `localhost:8321`.
2. **Describe what to watch:** a subscription per brand ("any of / must have / exclude / sources"), then
   **Collect** once or switch on the scheduler.
3. **Act on the verdict:** the situation page leads with the level and its reasons, then the stories driving
   it and the evidence quality; triage the inbox, set alert rules (Slack, Feishu, DingTalk, WeCom, email,
   webhook) after replaying them over the past 30 days, or let an agent read and triage through MCP.

## Why this and not the alternatives
| | EchoWatch | Hosted listening suites | Google Alerts |
|---|---|---|---|
| Where data lives | One SQLite file on your machine | Vendor's cloud | Google |
| What you get first | A verdict with the reasons that triggered it | Dashboards to interpret | An email digest |
| Traceability | Every verdict has a receipt (SHA-256 of the exact inputs and thresholds, `/api/receipt`), reproducible anywhere | Black-box score | None |
| Labelled numbers | Every figure is marked measured / estimated / pending; unknown shows "—", never 0 | Mixed; missing data shown as 0 | — |
| Baseline | Per source, counted from the day that source was first collected (a new source is not a "surge") | Fixed window | None |
| Alerts | Replay a rule over 30 days before relying on it; the alert log records why nothing was sent | Wait for a real alert | Email only |
| Agent access | MCP tools that can triage, not only read; alert payloads carry `next_calls`; REST API v1 | Varies, usually a paid read-only API | None |
| Sources | 15 keyless public sources + any RSS / JSON API / HTML list via one TOML file | Broad, incl. closed platforms | News and web |
| Cost | Free (MIT), your hardware | Subscription | Free |

## Evidence
- **Tests:** 161 automated tests on `main`, run in CI on Python 3.11–3.13, plus Docker build, the WCAG
  contrast gate (zh/en, light/dark, phone/desktop) and the DNA drift check. Each test file also runs standalone.
- **Real runs:** dated run records in [`docs/evidence/`](evidence/README.md) (per source, alerts, MCP,
  briefs, Docker); a public sandbox demo at demo.vertciti.com that collects from real public sources and keeps
  31 days of history (about 7,000 mentions in November 2026; see Limits for its state).
- **Measured, not claimed:** the sentiment eval in [`evals/`](../evals/README.md) records the lexicon
  baseline at 57% accuracy on 70 labelled cases — reliable on plain English, weak on negation, mixed
  sentiment and sarcasm, blind to Chinese.
- **Recovery:** a backup and restore drill has been run and recorded: 1.0 s from copy to serving, nothing
  lost ([RUNBOOK.md § Restore](RUNBOOK.md#4-restore)).
- **What we cannot show yet:** an LLM-backend eval (needs a key), the demo's home page under 3 s at
  7,000 mentions (#57 is the fix, #59 the platform block), a release tag with SBOM, CodeQL while the repo is
  private, real customer usage.

## Limits and risks
- **Will not do:** collect from platforms that need login or an API key; scrape paywalled content; paid or
  licensed data sources; profile individuals.
- **Known limits:**
  - sentiment is a lexicon estimate, English only, labelled as such everywhere;
  - the full-text index does not segment Chinese, so CJK text falls back to substring search;
  - Bluesky and Reddit return only the newest posts;
  - the verdict needs a few days of history before a baseline exists;
  - story clustering reads the newest 400 mentions of a window;
  - one SQLite file per workspace (fine into the millions of rows, not a multi-tenant service).
- **The public demo** depends on a Vercel project that has hit platform limits
  ([#49](https://github.com/HUIIIM/echowatch/issues/49), [#59](https://github.com/HUIIIM/echowatch/issues/59)).
- **Security and privacy:**
  - data stays in the operator's database file;
  - optional accounts with roles (viewer / editor / admin) and API tokens; hash-chained audit log;
  - retention: `retention_days` deletes automatically, `echowatch prune` manually;
  - the public demo shows authors as pseudonyms, keeps each visitor's changes in a private copy cleared
    after 6 idle hours, and keeps outbound actions (push, collection, LLM calls) switched off;
  - report vulnerabilities via [SECURITY.md](../SECURITY.md).

## How it connects to other vertciti products
- **Feeds agents and the Jarvis hub:** the MCP server (`echowatch-mcp`) and REST API let any vertciti agent
  ask "what is the situation for X"; verdict receipts and alert outcomes are machine-readable JSON, so the
  hub can use them as sentiment signals without a manual relay.
- **Feeds vertciti.com:** the website's EchoWatch page and status card link to the live demo and cite its
  measured readings, not self-reported claims.
- **Fed by:** the vertciti DNA design system (vendored `static/dna/dna.css`, drift-checked in CI) and the
  HUIIIM standards audit (`standards/audit.py`, #42), whose failing checks become this repo's work items.

## Roadmap
| Stage | Content | Exit criterion |
|---|---|---|
| Now | Demo back up and fast (#57, #59); security hardening (#40/#41/#45/#48, #66) merged | `/`, `/events` 200 under 3 s on the live demo; audit score ≥ 90 with no failing MUST |
| Next | LLM sentiment eval with recorded results; Chinese lexicon and CJK tokenizer; first tagged release with SBOM and provenance | Eval accuracy recorded per backend; `v0.3.0` on GHCR |
| Later | Silence detection (alert when expected coverage does not appear); closed-platform imports via official exports; multi-workspace hosting | A customer running it on real data for 30 days |

## Metrics
- **North star:** time from the first mention of a developing story to the alert that names it.
- **Guardrails:**
  - false alerts: a calm day is not judged "elevated" (tests cover new installs and late-added sources);
  - no invented numbers: unknown shows "—";
  - sentiment eval accuracy per backend;
  - demo SLO: `/healthz` 200 and `/` time to first byte under 3 s;
  - outbound safety: zero SSRF or credential leaks; zero failing MUST checks in the standards audit.
