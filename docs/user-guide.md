# User guide

English · [简体中文](zh/user-guide.md)

The dashboard has ten pages, in the order you work: judge → read → drill → compare → act →
configure → deliver. A first-run guide on the Situation page walks through subscription → collection
→ alerts. Every page is bilingual (`?lang=en`), follows your OS light/dark setting, works
on a phone, and prints cleanly.

Two conventions hold everywhere:

- **Caliber tags** — ■ green *measured*, ■ yellow *estimated*, □ outline *pending*. See
  [Concepts](concepts.md#caliber-tags).
- **Unknown is "—"**, never 0.

---

## Situation `/`

*Do I need to act right now — and why?*

| Zone | What it shows |
|---|---|
| Scope bar | Window (24h / 7d / 30d) and scope (all, or one subscription). `+ Subscriptions` adds one. |
| **01 Verdict** | Calm / Watch / Elevated / Alert / Insufficient data, a one-line reading, the **evidence-quality** score (how hard the evidence is — not how bad things are), the reasons that fired, and the **distance to the next level**. Right column: caliber legend and the **verdict receipt**. Buttons: export the one-pager (print), open the triage inbox. |
| **02 Key numbers** | Mentions (vs previous window), negative share, active stories, source coverage — each tagged with its caliber. Click through to the detail. |
| **03 Volume & sentiment** | Daily mentions with numbered **annotation flags** (add one with the form under the chart), sentiment split (click a segment to filter mentions), daily mean sentiment — days without mentions break the line, never interpolated. |
| **04 Stories** | Multi-mention story clusters, ranked, with negative share, first-seen source and sparkline. |
| **05 Source × sentiment** | Per-source counts, share, negatives and mean score. |
| **06 Data health** | Each source's last successful store: fresh (≤ 24h), stale (≤ 7d), stalled. |
| **07 Caliber & assumptions** | Every verdict rule and the evidence-quality breakdown, verbatim. |

**Export one-pager**: the print stylesheet turns the page into a one-page situation sheet (folded
zones open automatically).

## Mentions `/mentions` — the triage inbox

*What exactly is being said, and what have we done about it?*

- **Status tabs**: Inbox (everything except ignored) · New · To do · Done · Ignored · All, with
  counts.
- **Filters**: subscription, source, sentiment, window; full-text search from the header box
  (matches highlighted).
- **Per mention**: To do / Done / Ignored (click the active one again to reset to New), **Tags &
  note**, **Mute author**.
- **Bulk**: tick mentions, then apply a status to all of them.
- **Paging**: 100 mentions per page, with previous / next.
- **Export CSV**: exactly the rows the current filters show, with item key, caliber, triage status,
  tags and note. Opens cleanly in Excel.

## Events `/events`

Story clusters for the window, and **spike days** (≥ 1.5× the median of the other days) with
their sources and top titles — the same caliber as briefs and the `hot_events` MCP tool.

## Compare `/compare` — share of voice

Every subscription side by side, same window, same caliber: a share-of-voice bar, then verdict,
mentions, share, negative share, volume ratio, evidence quality and a sparkline. Mentions that match
more than one subscription count once in each; the page says how many.

**AI recommendation share** (Zone 03): across the latest "recommended alternatives" answers from
every model and scope, how often each subscription is named and its mean rank — the answer-engine
counterpart of share of voice.

## AI answers `/ai`

*How do language models describe us?*

- **Perception gap**: mean sentiment of the latest model answers minus real mentions (30d).
- **Snapshots**: one row per day — mean sentiment and your **rank among recommended
  alternatives** ("not listed" is shown in orange).
- **Latest answers**: the three fixed questions and the model's replies, scored and labeled with the
  model id.

Answers are model output, not fact, and are stored apart from mentions. Take a snapshot with the
**Take a snapshot now** button (runs in the background) or `echowatch ai-answers --scope <name>
[--models a,b,c]` — several models in one run through one OpenAI-compatible router. Needs an LLM key;
without one nothing is asked or stored.

## Alerts `/alerts`

- **01 Current levels**: the 24h verdict for all mentions and every subscription — the watch board.
  **Check and send now** evaluates every rule immediately.
- **02 Routing rules**: scope, minimum level, destination and channel (webhook JSON, Slack, Feishu,
  DingTalk, WeCom or email; detected from the destination by default), optional signing secret,
  quiet hours with a UTC offset (windows may cross midnight), weekend mute. **Send test** next to a
  rule sends a test digest right away so you know the channel works.
- **03 Delivery log**: every evaluation: delivered, failed (with the error), in-app only, held
  (quiet), deduped (same or lower level within 12h), with details.

A rule sends a level at most once per 12 hours unless it **escalates**. Messages are digests: level,
reasons, top three stories with links; JSON payloads also carry `next_calls` — the MCP calls an
agent should make to investigate.

## Subscriptions `/subscriptions` — the query builder

Left: existing subscriptions with their query chips (plain = any of, `+` = must contain, `−` =
excluded), 7-day volume and current 24h verdict; edit or delete (deleting also removes its alert
rules).

Right: the builder. **Preview hits** shows the count for the last 7 days, how many the exclusions
blocked, and three sample matches — before anything is saved.

## Data sources `/sources`

*Where do we listen, and how often?*

- **01 Collect now** — every enabled source × every subscription term, in the background; shows the
  search terms derived from your subscriptions.
- **02 Auto-collect** — switch on the built-in schedule (interval 5–1440 minutes; alerts are checked
  after every round) and set the retention period.
- **03 Data sources** — all 15 sources with type, freshness, total, last run (+new / fetched, or
  *failed* with the error on hover) and an **On/Off** switch.
- **04 Run log** — every fetch: time, source, term, new/fetched, result.
- **05 Import CSV** — choose a file (≤ 3 MB in the browser; larger via `echowatch import`) or paste
  CSV from Brandwatch, Meltwater, Talkwalker, Brand24 or a spreadsheet; columns are recognized by name.
- **06 Blind spots** — the platforms EchoWatch cannot see and why (X, Instagram/Facebook, TikTok,
  LinkedIn, YouTube without a key, WeChat/Weibo, broadcast, private content). Verdicts never claim
  coverage of them.

## Briefs `/briefs`

Generated brief files (Markdown or HTML with SVG charts) from `briefs/` next to the database.
Generate one with the form at the top (keyword, period, format), `echowatch brief --keyword Acme
--period 7d`, or the `generate_brief` MCP tool. Click a file name (or **Open**) to read it in the
browser, **Download** to save it.

## Settings `/settings`

Data-source health, collection schedule, analysis backend (LLM configured or lexicon baseline),
LLM and SMTP setup hints, **display time zone** (times on every page; storage stays UTC), MCP
connection snippet, storage location and range, **mutes** (add / remove), timeline
**annotations** (remove), the caliber version, plus:

- **Backup & retention** — download a consistent database snapshot; delete mentions older than N
  days now.
- **Access control** — whether sign-in is required (`ECHOWATCH_PASSWORD`) and sign out.
- **Audit log** — who changed what and when: actor *dashboard*, *cli*, *mcp* (agents) or
  *scheduler*; notes and imported content are never copied into it.

---

## Keyboard, print and accessibility

All controls are real links, buttons and forms (no client-side framework); every touch target is at
least 44 px; focus rings are visible; colors are never the only signal (every status also has a word).

## Keyboard

| Keys | Does |
|---|---|
| `/` | Focus the search box |
| `?` | Show every shortcut |
| `g` then `s` `m` `e` `c` `i` `a` `u` `d` `b` `t` | Situation, Mentions, Events, Compare, AI answers, Alerts, Subscriptions, Data sources, Briefs, Settings |
| ⌘K / Ctrl+K | Command palette: type to filter pages, or press Enter to search mentions for what you typed |
| Esc | Close the table or palette |

Shortcuts never fire while you type in a field or while an input method (Chinese, Japanese) is composing.
