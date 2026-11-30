# D4 dashboard live run - 2026-10-13

Stack: project `.venv` (fastapi 0.143.0, uvicorn 0.54.0, Jinja2 3.1.6),
`python -m listen_mvp.web.app` on 127.0.0.1:8321, DB `data/listen.db` (187 items).
Handlers in `listen_mvp/web/app.py` now read real store/search/analysis data.

## Route results (all curled live)

| route | HTTP | key real-data fragments |
|---|---|---|
| GET / | 200 | total=187, last_24h=61, today_utc=48, sources=[('gdelt', 75), ('hn', 50), ('bluesky', 25), ('reddit', 22), ('rss', 7), ('techcrunch', 7), ('web', 1)], hot_events=5, top hot date=2026-10-10 ratio=52.0 |
| GET /mentions | 200 | 50 items returned (limit 50); first: "" (bluesky, 2026-10-14T03:49:34+00:00) |
| GET /mentions?q=AI&limit=3 | 200 | data_sources=['search'], 3 FTS5 hits; first hit: "", snippet: 'Pluto Security nabs $42M to help enterprises secure their [AI] agents\n->SiliconA' |
| GET /events | 200 | 8 spike events; top: 2026-10-10 mentions=52 ratio=52.0 |
| GET /briefs | 200 | 2 generated briefs listed: [('brief-AI-7d.html', 4804), ('brief-AI-7d.md', 3193)] |
| GET /settings | 200 | app=EchoWatch, store total=187, sources=['bluesky', 'gdelt', 'hn', 'reddit', 'rss', 'techcrunch', 'web'], subscriptions=5, known_metrics=['spike_ratio', 'volume', 'negative_ratio'] |

## Notes

- Overview sentiment_distribution is null with status "pending - sentiment
  backend not wired; no scores invented" (analysis.sentiment is still a stub).
- /events serves volume-spike events via report.weekly.compute_hot_events -
  the same caliber as the brief and the MCP hot_events tool; story
  clustering (analysis.cluster) is still a stub and the response says so.
- /briefs lists files in `data/briefs/`; for this run one real brief was
  generated first via `weekly.render_brief(store, "AI", period="7d")` in
  both formats (brief-AI-7d.md 3126 chars rendered, brief-AI-7d.html).
- /mentions?q= syncs the FTS5 index when its row count drifts from the
  store (187 items indexed for this run).

## Verdict

All five routes live on real data: 6/6 requests HTTP 200 with real
fragments above (totals match the store: 187 items).
