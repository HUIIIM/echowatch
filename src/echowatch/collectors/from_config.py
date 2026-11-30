"""Config-driven collectors: add a source with TOML, not code.

This is the C2 equivalent implementation. yuqing's Spider-flow gives
users a drag-and-drop flow editor for defining new crawlers; EchoWatch
gives them a declarative config file instead. A source is one .toml
file (see configs/README.md for the format):

    name = "techcrunch"
    type = "rss"                      # rss | json_api | html_list
    url_template = "https://techcrunch.com/feed/"
    cadence_minutes = 60

    [fields]
    title = "title"
    url = "link"

For html_list sources, `full_text` (boolean, default true) controls
whether each harvested link is then fetched and run through the
article extractor (echowatch.extract) so items carry body text, not
just anchor text. A link that fails to fetch or extract keeps its
link-only item; one bad page never fails the whole fetch.

`load_config()` validates a file and raises ConfigError with a precise
message for every problem it finds. `ConfigCollector` wraps a validated
config in the standard BaseCollector interface, so config sources flow
through fetch -> dedupe -> store exactly like code sources.

If "{keyword}" is absent from url_template the source cannot filter
server-side, so matches are filtered client-side on title+text.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import tomllib
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

from .. import netguard
from ..config import DEFAULT_USER_AGENT
from ..extract import extract_article
from ..models import Item
from .base import BaseCollector

SOURCE_TYPES = ("rss", "json_api", "html_list")

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")
_ALLOWED_PLACEHOLDERS = {"keyword"}

#: Per-type defaults for the [fields] mapping. A config only lists the
#: fields it wants to override.
_FIELD_DEFAULTS: dict[str, dict[str, str]] = {
    "rss": {
        "id": "guid",
        "title": "title",
        "url": "link",
        "author": "creator",
        "text": "description",
        "published": "pubDate",
    },
    "json_api": {
        "id": "id",
        "title": "title",
        "url": "url",
        "author": "author",
        "text": "text",
        "published": "published",
    },
    "html_list": {
        "id": "",
        "title": "",
        "url": "",
        "author": "",
        "text": "",
        "published": "",
    },
}


class ConfigError(ValueError):
    """A source config is invalid. The message names the exact problem."""


@dataclass
class SourceConfig:
    """One validated source definition, ready to instantiate."""

    name: str
    type: str
    url_template: str
    cadence_minutes: int = 60
    items_path: str = ""  # json_api: dotted path to the result array
    fields: dict = field(default_factory=dict)
    timeout: int = 30
    full_text: bool = True  # html_list only: fetch + extract each link
    path: Path | None = None

    def field_path(self, key: str) -> str:
        return self.fields.get(key) or _FIELD_DEFAULTS[self.type][key]


def load_config(path: str | Path) -> SourceConfig:
    """Load and validate one TOML source config.

    Raises ConfigError (never a bare KeyError/TOMLDecodeError) with a
    message that names the file and the offending field.
    """
    path = Path(path)
    label = f"{path}"
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError:
        raise ConfigError(f"{label}: file not found") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{label}: invalid TOML: {exc}") from None

    def required(key: str) -> object:
        if key not in data:
            raise ConfigError(f"{label}: missing required field '{key}'")
        return data[key]

    name = required("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError(
            f"{label}: field 'name' must be a lowercase id matching "
            f"[a-z0-9][a-z0-9_-]*, got {name!r}"
        )

    stype = required("type")
    if stype not in SOURCE_TYPES:
        raise ConfigError(
            f"{label}: unknown type {stype!r} "
            f"(expected one of: {', '.join(SOURCE_TYPES)})"
        )

    url_template = required("url_template")
    if not isinstance(url_template, str) or not url_template.strip():
        raise ConfigError(f"{label}: field 'url_template' must be a non-empty string")
    unknown = set(_PLACEHOLDER_RE.findall(url_template)) - _ALLOWED_PLACEHOLDERS
    if unknown:
        bad = ", ".join("{" + u + "}" for u in sorted(unknown))
        raise ConfigError(
            f"{label}: url_template has unsupported placeholder(s) {bad} "
            "(only {keyword} is supported)"
        )
    probe = url_template.replace("{keyword}", "probe")
    parts = urllib.parse.urlsplit(probe)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ConfigError(
            f"{label}: url_template {url_template!r} does not produce a "
            "valid http(s) URL (scheme and host are required)"
        )

    cadence = data.get("cadence_minutes", 60)
    if not isinstance(cadence, int) or isinstance(cadence, bool) or cadence <= 0:
        raise ConfigError(
            f"{label}: field 'cadence_minutes' must be a positive integer, "
            f"got {cadence!r}"
        )

    items_path = data.get("items_path", "")
    if not isinstance(items_path, str):
        raise ConfigError(f"{label}: field 'items_path' must be a string")

    fields = data.get("fields", {})
    if not isinstance(fields, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in fields.items()
    ):
        raise ConfigError(f"{label}: [fields] must map field names to string paths")
    known_fields = set(_FIELD_DEFAULTS[stype])
    bad_keys = set(fields) - known_fields
    if bad_keys:
        raise ConfigError(
            f"{label}: [fields] has unknown key(s) {sorted(bad_keys)} "
            f"(allowed: {sorted(known_fields)})"
        )

    timeout = data.get("timeout", 30)
    if not isinstance(timeout, int) or timeout <= 0:
        raise ConfigError(f"{label}: field 'timeout' must be a positive integer")

    full_text = data.get("full_text", True)
    if not isinstance(full_text, bool):
        raise ConfigError(
            f"{label}: field 'full_text' must be a boolean, got {full_text!r}"
        )

    return SourceConfig(
        name=name,
        type=stype,
        url_template=url_template,
        cadence_minutes=cadence,
        items_path=items_path,
        fields=dict(fields),
        timeout=timeout,
        full_text=full_text,
        path=path,
    )


def discover_configs(directory: str | Path) -> dict[str, SourceConfig]:
    """Validate every *.toml in a directory; returns {name: SourceConfig}.

    Only the top level is scanned, so configs/templates/ (starting
    points meant to be copied and edited) is never picked up as live
    sources. A missing directory yields an empty dict.
    """
    d = Path(directory)
    found: dict[str, SourceConfig] = {}
    if not d.is_dir():
        return found
    for f in sorted(d.glob("*.toml")):
        cfg = load_config(f)
        if cfg.name in found:
            raise ConfigError(f"{f}: duplicate source name '{cfg.name}'")
        found[cfg.name] = cfg
    return found


def config_schedules(directory: str | Path) -> list:
    """SourceSchedule entries for every config source in a directory.

    `cadence_minutes` in a config maps 1:1 onto
    scheduler.SourceSchedule.interval_minutes.
    """
    from ..scheduler import SourceSchedule

    return [
        SourceSchedule(source=cfg.name, interval_minutes=cfg.cadence_minutes)
        for cfg in discover_configs(directory).values()
    ]


# ---------------------------------------------------------------------------
# value helpers
# ---------------------------------------------------------------------------


def _dig(obj: object, path: str) -> object:
    """Walk a dotted path ("hits", "response.docs") through dicts/lists."""
    if not path:
        return obj
    cur = obj
    for seg in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(seg)
        elif isinstance(cur, list) and seg.isdigit():
            idx = int(seg)
            cur = cur[idx] if idx < len(cur) else None
        else:
            return None
        if cur is None:
            return None
    return cur


def _as_str(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return ""
    return str(value).strip()


def _parse_datetime(value: object) -> datetime | None:
    """Best-effort timestamp parse: epoch (s/ms), ISO 8601, RFC 822,
    and GDELT's %Y%m%dT%H%M%SZ. Naive results are assumed UTC."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        ts = float(value)
        if ts > 1e12:  # milliseconds
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return _parse_datetime(float(text))
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(text)
        if dt is not None:
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        pass
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _keyword_match(keyword: str, item: Item) -> bool:
    """Client-side keyword filter for sources that cannot filter
    server-side. Word-boundary match on title+text, case-insensitive."""
    haystack = f"{item.title} {item.text}"
    return re.search(r"\b" + re.escape(keyword) + r"\b", haystack, re.IGNORECASE) is not None


def _fallback_id(url: str, title: str) -> str:
    if url:
        return url
    return "sha256:" + hashlib.sha256(title.encode("utf-8")).hexdigest()[:24]


def _http_get(url: str, timeout: int) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_USER_AGENT})
    with netguard.urlopen(req, timeout=timeout) as resp:  # egress guard: no local/LAN/metadata hosts
        return resp.read()


# ---------------------------------------------------------------------------
# per-type parsers
# ---------------------------------------------------------------------------


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(elem: ET.Element, name: str) -> str:
    """Text of the first child whose local tag name matches (RSS/Atom,
    namespace-insensitive). <link> prefers its href; <author> digs into
    a nested <name> (Atom shape)."""
    wanted = name.lower()
    for child in elem:
        if _local(child.tag) != wanted:
            continue
        if child.get("href"):
            return child.get("href", "").strip()
        if wanted == "author":
            for sub in child:
                if _local(sub.tag) == "name":
                    return (sub.text or "").strip()
        return (child.text or "").strip()
    return ""


_TAG_RE = re.compile(r"<[^>]+>")


def _clean_text(text: str) -> str:
    if "<" in text:
        text = html.unescape(_TAG_RE.sub(" ", text))
    return re.sub(r"\s+", " ", text).strip()


def _parse_feed(raw: bytes, cfg: SourceConfig) -> list[Item]:
    """RSS 2.0 / Atom parsing with stdlib ElementTree."""
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError(f"source '{cfg.name}': feed is not valid XML: {exc}") from None
    items: list[Item] = []
    for elem in root.iter():
        if _local(elem.tag) not in ("item", "entry"):
            continue
        title = _child_text(elem, cfg.field_path("title")) or _child_text(elem, "title")
        url = _child_text(elem, cfg.field_path("url")) or _child_text(elem, "link")
        author = _child_text(elem, cfg.field_path("author"))
        text = _clean_text(_child_text(elem, cfg.field_path("text")))
        published = _parse_datetime(_child_text(elem, cfg.field_path("published")))
        ext_id = _child_text(elem, cfg.field_path("id")) or _fallback_id(url, title)
        items.append(
            Item(
                source=cfg.name,
                external_id=ext_id,
                title=title,
                url=url,
                author=author,
                text=text,
                published_at=published,
                raw={},
            )
        )
    return items


def _parse_json_api(raw: bytes, cfg: SourceConfig) -> list[Item]:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"source '{cfg.name}': response is not valid JSON: {exc}") from None
    rows = _dig(payload, cfg.items_path) if cfg.items_path else payload
    if not isinstance(rows, list):
        raise ValueError(
            f"source '{cfg.name}': items_path {cfg.items_path!r} did not "
            "resolve to a list in the response"
        )
    items: list[Item] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = _as_str(_dig(row, cfg.field_path("title")))
        url = _as_str(_dig(row, cfg.field_path("url")))
        ext_id = _as_str(_dig(row, cfg.field_path("id"))) or _fallback_id(url, title)
        items.append(
            Item(
                source=cfg.name,
                external_id=ext_id,
                title=title,
                url=url,
                author=_as_str(_dig(row, cfg.field_path("author"))),
                text=_clean_text(_as_str(_dig(row, cfg.field_path("text")))),
                published_at=_parse_datetime(_dig(row, cfg.field_path("published"))),
                raw=row,
            )
        )
    return items


class _LinkExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            text = re.sub(r"\s+", " ", " ".join(self._text)).strip()
            if text:
                self.links.append((self._href, text))
            self._href = None
            self._text = []


def _parse_html_list(raw: bytes, base_url: str, cfg: SourceConfig) -> list[Item]:
    """html_list step 1: harvest <a> links (title = anchor text) from an
    index page. Body text is added afterwards by _add_full_text when the
    config's `full_text` is on (the default)."""
    parser = _LinkExtractor()
    parser.feed(raw.decode("utf-8", errors="replace"))
    items: list[Item] = []
    seen: set[str] = set()
    for href, text in parser.links:
        url = urllib.parse.urljoin(base_url, href)
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or url in seen:
            continue
        seen.add(url)
        items.append(
            Item(
                source=cfg.name,
                external_id=url,
                title=text,
                url=url,
                raw={},
            )
        )
        if len(items) >= 100:
            break
    return items


def _add_full_text(items: list[Item], cfg: SourceConfig) -> list[Item]:
    """html_list step 2: fetch each harvested link and extract the
    article body (echowatch.extract.extract_article) into item.text.

    Best-effort per link by design: a page that fails to fetch or yields
    no extractable text keeps its link-only item (anchor-text title,
    empty text) and the remaining links still run — one bad page never
    fails the whole fetch. An extracted title only fills in when the
    anchor text was empty; the anchor remains the title of record.
    """
    for item in items:
        if not item.url:
            continue
        try:
            raw = _http_get(item.url, cfg.timeout)
            title, text = extract_article(raw.decode("utf-8", errors="replace"))
        except Exception:
            continue
        if text:
            item.text = text
        if title and not item.title:
            item.title = title
    return items


# ---------------------------------------------------------------------------
# the collector
# ---------------------------------------------------------------------------


class ConfigCollector(BaseCollector):
    """A BaseCollector instantiated from a validated SourceConfig."""

    def __init__(self, config: SourceConfig) -> None:
        self.config = config
        self.source_id = config.name

    def fetch(self, keyword: str, since: datetime | None = None) -> list[Item]:
        cfg = self.config
        url = cfg.url_template.replace(
            "{keyword}", urllib.parse.quote(keyword or "", safe="")
        )
        raw = _http_get(url, cfg.timeout)
        if cfg.type == "rss":
            items = _parse_feed(raw, cfg)
        elif cfg.type == "json_api":
            items = _parse_json_api(raw, cfg)
        else:  # html_list
            items = _parse_html_list(raw, url, cfg)
            if cfg.full_text:
                items = _add_full_text(items, cfg)
        if keyword and "{keyword}" not in cfg.url_template:
            items = [i for i in items if _keyword_match(keyword, i)]
        if since is not None:
            items = [
                i
                for i in items
                if i.published_at is None or i.published_at >= since
            ]
        return items


def collector_from_config(path: str | Path) -> ConfigCollector:
    """Load one config file and return its collector."""
    return ConfigCollector(load_config(path))


def discover_collectors(directory: str | Path) -> dict[str, ConfigCollector]:
    """Instantiate every config source in a directory: {name: collector}."""
    return {
        name: ConfigCollector(cfg)
        for name, cfg in discover_configs(directory).items()
    }
