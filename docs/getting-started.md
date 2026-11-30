# Getting started

English · [简体中文](zh/getting-started.md)

Ten minutes from zero to a dashboard, a subscription, an alert rule and an agent connection.

## 1. Install

**Docker** (recommended for servers):

```bash
git clone https://github.com/HUIIIM/echowatch && cd echowatch
cp .env.example .env          # optional: LLM key, etc.
docker compose up -d          # dashboard on http://localhost:8321
```

Run CLI commands through the `cli` service: `docker compose run --rm cli <command>`.

**From source** (Python 3.11+):

```bash
git clone https://github.com/HUIIIM/echowatch && cd echowatch
python -m venv .venv && source .venv/bin/activate
pip install -e ".[web,mcp]"
echowatch version
```

Optional groups: `web` (dashboard), `mcp` (agent server), `render` (headless rendering of JS-heavy
pages; needs a local Chromium), `dev` (tests and lint).

## 2. Collect your first mentions

```bash
echowatch fetch --source hn --keyword "your brand"
echowatch fetch --source bluesky --keyword "your brand"
echowatch sources            # every available source, code and config
echowatch stats
```

Every source works without an API key. Re-running a fetch never stores a mention twice.

## 3. Define what you are watching

```bash
echowatch subs add --name "Acme" --any "Acme, Acme AI, acme.com" --exclude "acme anvil"
echowatch subs add --name "Globex" --any "Globex"     # a competitor, for share of voice
```

Or use the dashboard's **Subscriptions** page, which previews the last 7 days of hits before you
save.

## 4. Open the dashboard

```bash
echowatch serve              # http://127.0.0.1:8321 — Chinese by default, ?lang=en for English
```

Read the [User guide](user-guide.md) for every page. Start with **Situation**: the verdict, then the
stories driving it, then Zone 7 for the exact rules.

## 5. Keep collecting

On the **Sources** page, switch on **Auto-collect** and pick an interval. `echowatch serve` runs a
built-in scheduler: each round collects every enabled source for every subscription term, checks
your alert rules and applies the retention policy. No cron needed while the dashboard runs.

Prefer cron or systemd timers (or run collection without the dashboard)? See
[Operations › Scheduling](operations.md#scheduling).

## 6. Get alerted

On the **Alerts** page, add a rule: scope, minimum level, a destination and quiet hours. Paste a
Feishu, DingTalk, WeCom or Slack bot URL, any webhook URL, or `mailto:you@example.com` — the channel is
detected from the destination. Then press **Send test** next to the rule to confirm the message lands.

Every evaluation is logged on the Alerts page, including the reason when nothing was sent. Channel
details (signing secrets, SMTP): [Configuration › Alerts](configuration.md#alerts).

Tip: set your time zone on the **Settings** page (for example Beijing, UTC+8) so every time on the
dashboard reads in local time.

## 7. Connect your agent

```json
{ "mcpServers": { "echowatch": { "command": "echowatch-mcp" } } }
```

Ask it things like *"What's the situation for Acme today, and what is driving it?"* — it will call
`situation`, then `search_mentions`, and can mark mentions for follow-up with `triage_mention`.
Reference: [MCP](mcp.md).

## 8. Optional: an LLM backend

Set `ECHOWATCH_LLM_API_KEY` (any OpenAI-compatible endpoint; see [Configuration](configuration.md))
to enable LLM sentiment in briefs and MCP, and AI answer snapshots:

```bash
echowatch ai-answers --scope "Acme"
```

Without a key everything still works on the lexicon baseline — and nothing is ever made up.
