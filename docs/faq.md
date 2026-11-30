# FAQ

**What does it cost?**
Nothing. MIT-licensed, self-hosted, no per-seat pricing. Every built-in source works without an API
key. An LLM backend is optional and billed by whichever provider you choose.

**Does my data leave my machine?**
No. Mentions and all workspace state live in one local SQLite file. The only outbound calls are the
collectors you run, your configured LLM endpoint (if any) and the webhooks you configure.

**How is this different from Brandwatch / Meltwater / Talkwalker?**
They are hosted suites with proprietary data networks (licensed social firehoses, broadcast,
print). EchoWatch is self-hosted and agent-native: verdict-first, every number labeled, reproducible
receipts, and an MCP server so your AI agent can query and act. It does not resell licensed data —
X/TikTok/Instagram firehoses are out of scope. See the
[market analysis](research/market-analysis-2026-10-22.md).

**Why does the verdict say "Insufficient data"?**
Fewer than 5 mentions in the window. Collect more, or widen the window to 7d/30d.

**Why is the volume ratio "—"?**
There is no history before the window to compare against — typically because every mention in the
window comes from a newly connected source. EchoWatch will not report a spike from an onboarding
backfill. The ratio appears once the source has history.

**The verdict is "Elevated" but the evidence quality is low — what now?**
Treat it as a lead, not a conclusion. Evidence quality measures sample size, source spread,
comparable baseline and freshness — check which part is missing in Zone 7.

**Is the sentiment accurate?**
The dashboard uses a lexicon baseline (labeled *estimated*); it is fast and free but coarse. With an
LLM key, briefs and MCP use the LLM and say so. Never treat a single mention's score as ground truth.

**Can I monitor Chinese / Japanese sources?**
Subscriptions match CJK terms correctly. Full-text search (FTS5) uses a space-based tokenizer, so
search quality on CJK text is limited until a dedicated tokenizer is added.

**Can several people use it?**
Yes, with one shared password (`ECHOWATCH_PASSWORD`); the audit log records every change. Per-user
accounts and roles are on the [roadmap](../ROADMAP.md) — until then use an SSO proxy for per-user
identity.

**Which platforms can't it see?**
X, Instagram/Facebook, TikTok and LinkedIn have no free search API; WeChat/Weibo have no open one.
They are listed on the Sources page as blind spots — import their official CSV exports instead.

**How do I add a source?**
Write one TOML file in `configs/` ([format](../configs/README.md)). For anything else, a collector is
one Python class with `fetch(keyword, since)`.

**I upgraded from 0.1 and my MCP config broke.**
Replace `python -m listen_mvp.mcp_server` with `echowatch-mcp`. See
[Operations › Upgrades](operations.md#upgrades).
