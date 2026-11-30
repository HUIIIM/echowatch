# Source configs: add a source with a file, not code

EchoWatch's C2 equivalent implementation. yuqing defines new crawlers in
a drag-and-drop flow editor (Spider-flow); EchoWatch defines them in a
declarative TOML file instead — same user capability (add a source
without touching the codebase), zero UI machinery.

One file per source in this directory (`configs/<name>.toml`). Files in
`configs/templates/` are starting points: copy one here, edit the URL
and field mapping, done. The loader is
`echowatch/collectors/from_config.py`; every file is validated at load
time and any problem raises an error naming the file and field.

## Format

```toml
name = "techcrunch"                       # required
type = "rss"                              # required: rss | json_api | html_list
url_template = "https://techcrunch.com/feed/"   # required
cadence_minutes = 60                      # optional, default 60
items_path = "articles"                   # json_api only, optional
timeout = 30                              # optional, seconds

[fields]                                  # optional; per-type defaults apply
title = "title"
url = "link"
author = "creator"
text = "description"
published = "pubDate"
id = "guid"
```

### Top-level fields

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Source id: lowercase `[a-z0-9][a-z0-9_-]*`. Stored as `Item.source` on every collected item; also the name used by `fetch --source <name>` and the scheduler. Must be unique across the directory. A code collector with the same name shadows the config source. |
| `type` | yes | One of `rss`, `json_api`, `html_list`. Anything else is a load error. |
| `url_template` | yes | The endpoint to fetch. May contain `{keyword}`, which is replaced by the URL-quoted search keyword at fetch time; it is the only supported placeholder — any other `{...}` is a load error. After substitution the URL must be a valid http(s) URL. |
| `cadence_minutes` | no (60) | How often the scheduler runs this source. Maps 1:1 onto `scheduler.SourceSchedule.interval_minutes`. |
| `items_path` | no ("") | `json_api` only: dotted path to the result array inside the response (e.g. `hits`, `articles`, `response.docs`). Empty means the response root is the array. |
| `timeout` | no (30) | HTTP timeout in seconds. |

### `[fields]` — where each Item attribute comes from

All values are strings; all keys are optional (defaults below). Unknown
keys are a load error.

| Key | Meaning |
|---|---|
| `id` | The source platform's per-item id → `Item.external_id`. Empty/unresolvable falls back to the item URL, then to a hash of the title. |
| `title` | Headline → `Item.title`. |
| `url` | Canonical link → `Item.url`. |
| `author` | Author name/handle → `Item.author`. |
| `text` | Body/summary text → `Item.text` (HTML in feed descriptions is stripped). |
| `published` | Publication time → `Item.published_at`. Accepted formats: epoch seconds, epoch milliseconds, ISO 8601, RFC 822, and `%Y%m%dT%H%M%SZ` (GDELT). |

How a field value is interpreted depends on `type`:

- **`rss`** — the value is an XML element name inside each `<item>`
  (RSS 2.0) or `<entry>` (Atom), matched namespace-insensitively
  (`pubDate` finds `pubDate`; `creator` finds `dc:creator`). A `<link>`
  with an `href` attribute (Atom shape) yields the href.
  Defaults: `id="guid"`, `title="title"`, `url="link"`,
  `author="creator"`, `text="description"`, `published="pubDate"`.
- **`json_api`** — the value is a dotted path into each result object
  (e.g. `title`, `objectID`, `meta.author`). Numeric segments index
  into arrays.
  Defaults: `id="id"`, `title="title"`, `url="url"`, `author="author"`,
  `text="text"`, `published="published"`.
- **`html_list`** — skeleton support: the page is fetched and every
  `<a>` link is harvested (title = anchor text, url = resolved href,
  capped at 100). `[fields]` is not used; per-site extraction rules are
  what code collectors are for.

### Keyword and time filtering

- If `url_template` contains `{keyword}`, the server does the filtering
  and everything it returns is kept.
- If it does not (a plain feed URL), returned items are filtered
  client-side: the keyword must appear as a whole word in title+text
  (case-insensitive).
- `since` (CLI `--days`) drops items whose `published_at` is older;
  items with no parseable date are kept.

## Worked examples

**A blog's RSS feed** — copy `templates/rss.toml`, change two lines:

```toml
name = "arstechnica"
type = "rss"
url_template = "https://feeds.arstechnica.com/arstechnica/index"
cadence_minutes = 120
```

**GDELT global news** — copy `templates/gdelt.toml` to `configs/gdelt.toml`
as-is; then:

```
python -m echowatch.cli fetch --source gdelt --keyword "semiconductor"
```

**HN-shaped JSON API** — see `templates/json_api.toml`.

## Validation errors you may hit

All of these stop the load with a message naming file + field:

- `missing required field 'url_template'`
- `unknown type 'xml' (expected one of: rss, json_api, html_list)`
- `url_template has unsupported placeholder(s) {query} (only {keyword} is supported)`
- `url_template '...' does not produce a valid http(s) URL`
- `[fields] has unknown key(s) [...]`
- `duplicate source name '...'` (two files claiming one name)

## Live sources in this directory

- `techcrunch.toml` — TechCrunch RSS; the zero-code proof source
  (see `evidence/c2-config-source-run-2026-10-13.md`).
