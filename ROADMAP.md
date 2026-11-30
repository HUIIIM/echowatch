# Roadmap

Direction, not a promise. Ordered by the product test every item must pass: *which step of the
workflow (collect → judge → act → deliver) does it serve, how many steps does it save, and can its
numbers be labeled honestly?* Background: [market analysis](docs/research/market-analysis-2026-10-22.md),
[design rationale](docs/design/design-dna-and-enterprise-gap-2026-10-21.md).

## Shipped in 0.2

Verdict-first dashboard · evidence quality · calibers · receipts · distance to next level · triage
inbox · query builder · share of voice · graded alerts · AI answer visibility (multi-model) and AI
recommendation share · 15 sources (6 new, config-only) · Sources page with built-in scheduler · CSV
import · optional sign-in · audit log · retention · backup download · MCP over stdio and
token-gated HTTP with a prompt library · bilingual docs.

## Next (0.3)

| Item | Why |
|---|---|
| **Absence alerts** — alert when expected coverage does *not* appear (e.g. zero pickup 24h after a launch annotation) | No tool alerts on silence; reuses annotations + baseline |
| **Mute impact replay** — "if this mute were lifted, the verdict would be …" | Mutes must never hide a real crisis |
| **PDF / PPTX export** of the situation sheet and briefs | Today: print-to-PDF only |
| **Wikipedia edit monitoring** and **app-store / Google Places reviews** | Cheap, keyless, high-signal |
| **CJK tokenizer** for full-text search | Unlocks Chinese/Japanese sources |
| **Author profiles** built from collected mentions | First step toward a media-contact view |

## Later

- Multi-user with roles (viewer / analyst / admin) and per-user audit
- Licensed connectors behind explicit keys: X pay-per-use, YouTube Data API, NewsAPI
- Aspect-level sentiment and emotion (LLM, labeled)
- Press-release pickup tracking (annotation → 72h pickup report)
- Scheduled report delivery (email / Slack) of briefs
- Postgres backend option for multi-team scale

## Will not do

- **AVE / advertising value equivalency** — discredited by the industry (AMEC Barcelona Principles).
- **Engage / reply from inside the tool** — needs platform write access and account custody;
  conflicts with read-only, self-hosted.
- **Scraping platforms against their terms** — blind spots are declared instead.

Have a use case that should move something up? Open a
[feature request](https://github.com/HUIIIM/echowatch/issues/new?template=feature_request.yml).
