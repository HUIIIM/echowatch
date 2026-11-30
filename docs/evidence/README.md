# Evidence

Dated run logs proving each capability on real data at the time it landed. They are records:
commands and module paths are kept exactly as they were run.

> Before v0.2.0 the Python package was named `listen_mvp` and the default database was
> `data/listen.db`. Read `python -m listen_mvp.cli …` in these logs as `echowatch …` today.

| Capability | Evidence |
|---|---|
| Hacker News collector | [hn-run-2026-10-13.md](hn-run-2026-10-13.md) |
| GDELT collector / config source | [gdelt-run-2026-10-13.md](gdelt-run-2026-10-13.md) · [gdelt-config-run-2026-10-14.md](gdelt-config-run-2026-10-14.md) |
| RSS · Reddit · Bluesky | [rss-run-2026-10-13.md](rss-run-2026-10-13.md) · [reddit-run-2026-10-13.md](reddit-run-2026-10-13.md) · [bluesky-run-2026-10-13.md](bluesky-run-2026-10-13.md) |
| Config-defined sources | [c2-config-source-run-2026-10-13.md](c2-config-source-run-2026-10-13.md) · [html-list-run-2026-10-14.md](html-list-run-2026-10-14.md) |
| Headless rendering | [c5-render-run-2026-10-13.md](c5-render-run-2026-10-13.md) · [c5-live-render-run-2026-10-14.md](c5-live-render-run-2026-10-14.md) · probe: [c5_live_render_probe.py](c5_live_render_probe.py) |
| Sentiment · clustering · cross-analysis | [sentiment-run-2026-10-13.md](sentiment-run-2026-10-13.md) · [cluster-run-2026-10-13.md](cluster-run-2026-10-13.md) · [cross-run-2026-10-13.md](cross-run-2026-10-13.md) |
| LLM backend (live, CI) | [llm-live-proof-2026-10-14.md](llm-live-proof-2026-10-14.md) |
| Spike → alert → webhook | [alert-e2e-run-2026-10-13.md](alert-e2e-run-2026-10-13.md) |
| MCP server | [mcp-run-2026-10-13.md](mcp-run-2026-10-13.md) · client: [mcp_client.py](mcp_client.py) |
| Briefs | [brief-run-2026-10-13.md](brief-run-2026-10-13.md) · samples: [md](sample-brief-cross-2026-10-13.md), [html](sample-brief-cross-2026-10-13.html) |
| Dashboard (v1 JSON) · Docker | [dashboard-run-2026-10-13.md](dashboard-run-2026-10-13.md) · [docker-run-2026-10-13.md](docker-run-2026-10-13.md) |
| Dashboard v2/v2.1 | screenshots in [../assets/screenshots/](../assets/screenshots/) |
