"""Workspace state: what the operator decides, next to what was collected.

The `items` table (store.py) holds collected mentions and is append-only.
Everything a person (or an agent over MCP) *decides* lives here, in the
same SQLite file, so one backup carries both:

    subscriptions  structured queries - the subscription axis of every page
                   (any-of terms, must-have terms, excluded terms, sources);
                   no boolean string syntax is ever shown to the user
    mutes          authors / terms muted everywhere (noise control)
    triage         per-mention handling state: status, tags, note
    alert_rules    graded alert routing per subscription: minimum level,
                   channel (generic JSON, Slack, Feishu, DingTalk, WeCom or
                   email), optional signing secret, quiet hours, weekend mute
    alert_log      every evaluation outcome, delivered or held back, with why
    annotations    dated timeline markers ("launch day", "outage")
    settings       key/value operator settings (auto-collect, retention, ...)
    source_settings per-source on/off for scheduled and dashboard collection
    collection_runs every fetch: source, keyword, counts, error
    audit_log      every write: when, who (a person's email, or cli / mcp /
                   scheduler), what
    users, api_tokens  people, roles and hashed API tokens (accounts.py)

Pure stdlib. Every write stamps updated_at in UTC ISO-8601.
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .accounts import SCHEMA as ACCOUNTS_SCHEMA
from .models import Item

SCHEMA = """
CREATE TABLE IF NOT EXISTS subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    any_terms TEXT NOT NULL DEFAULT '[]',
    all_terms TEXT NOT NULL DEFAULT '[]',
    exclude_terms TEXT NOT NULL DEFAULT '[]',
    sources TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mutes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('author', 'term')),
    value TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (kind, value)
);
CREATE TABLE IF NOT EXISTS triage (
    item_key TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('todo', 'done', 'ignored')),
    tags TEXT NOT NULL DEFAULT '[]',
    note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alert_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subscription_id INTEGER,
    min_level TEXT NOT NULL DEFAULT 'elevated' CHECK (min_level IN ('watch', 'elevated', 'alert')),
    webhook_url TEXT NOT NULL DEFAULT '',
    payload_format TEXT NOT NULL DEFAULT 'json',
    secret TEXT NOT NULL DEFAULT '',
    quiet_start INTEGER,
    quiet_end INTEGER,
    weekend_mute INTEGER NOT NULL DEFAULT 0,
    tz_offset_hours REAL NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alert_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id INTEGER NOT NULL,
    subscription_id INTEGER,
    scope TEXT NOT NULL,
    level TEXT NOT NULL,
    outcome TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    fired_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_settings (
    name TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS collection_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    keyword TEXT NOT NULL,
    fetched INTEGER NOT NULL,
    inserted INTEGER NOT NULL,
    error TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    prev_hash TEXT NOT NULL DEFAULT '',
    hash TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS saved_views (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    params TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS annotations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL,
    label TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

TRIAGE_STATUSES = ("todo", "done", "ignored")
#: Alert delivery formats (validated here, not by a CHECK constraint, so a
#: new channel never needs a table rebuild).
PAYLOAD_FORMATS = ("json", "slack", "feishu", "dingtalk", "wecom", "email")
LEVELS = ("watch", "elevated", "alert")  # alert severity order, low -> high


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def item_key(item: Item) -> str:
    """The cross-table identity of a mention (same key FTS5 uses)."""
    return f"{item.source}:{item.external_id}"


def split_terms(text: str) -> list[str]:
    """Form input -> clean term list. Commas, newlines or Chinese commas separate."""
    parts = re.split(r"[,\n，、;；]+", text or "")
    seen: list[str] = []
    for p in parts:
        term = " ".join(p.split()).strip()
        if term and term.lower() not in (s.lower() for s in seen):
            seen.append(term)
    return seen


_TAG_RE = re.compile(r"<[^>]+>")


def _haystack(item: Item) -> str:
    text = f"{item.title} {item.text} {item.author}"
    return " ".join(html.unescape(_TAG_RE.sub(" ", text)).lower().split())


def term_in(term: str, haystack: str) -> bool:
    """Whole-word match for Latin terms, substring match for CJK terms."""
    t = term.lower().strip()
    if not t:
        return False
    if re.search(r"[^\x00-\x7f]", t):
        return t in haystack
    return re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", haystack) is not None


@dataclass
class Subscription:
    id: int | None
    name: str
    any_terms: list[str] = field(default_factory=list)
    all_terms: list[str] = field(default_factory=list)
    exclude_terms: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)

    def matches(self, item: Item) -> bool:
        if self.sources and item.source not in self.sources:
            return False
        hay = _haystack(item)
        if self.any_terms and not any(term_in(t, hay) for t in self.any_terms):
            return False
        if not all(term_in(t, hay) for t in self.all_terms):
            return False
        return not any(term_in(t, hay) for t in self.exclude_terms)

    def describe(self) -> str:
        """Human-readable query, for logs and webhook payloads (never a boolean string in the UI)."""
        bits = []
        if self.any_terms:
            bits.append("any of: " + ", ".join(self.any_terms))
        if self.all_terms:
            bits.append("all of: " + ", ".join(self.all_terms))
        if self.exclude_terms:
            bits.append("excluding: " + ", ".join(self.exclude_terms))
        if self.sources:
            bits.append("sources: " + ", ".join(self.sources))
        return "; ".join(bits) or "everything"

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "any_terms": self.any_terms,
                "all_terms": self.all_terms, "exclude_terms": self.exclude_terms,
                "sources": self.sources}


@dataclass
class Mutes:
    authors: set[str] = field(default_factory=set)
    terms: list[str] = field(default_factory=list)

    def hides(self, item: Item) -> bool:
        if item.author and item.author.lower() in self.authors:
            return True
        if self.terms:
            hay = _haystack(item)
            return any(term_in(t, hay) for t in self.terms)
        return False

    def apply(self, items: list[Item]) -> tuple[list[Item], int]:
        """(kept items, muted count)."""
        if not self.authors and not self.terms:
            return list(items), 0
        kept = [i for i in items if not self.hides(i)]
        return kept, len(items) - len(kept)


@dataclass
class AlertRule:
    id: int | None
    subscription_id: int | None  # None = all mentions
    min_level: str = "elevated"
    webhook_url: str = ""
    payload_format: str = "json"
    secret: str = ""  # Feishu / DingTalk signing secret; never rendered back
    quiet_start: int | None = None  # local hour 0-23, inclusive
    quiet_end: int | None = None  # local hour 0-23, exclusive
    weekend_mute: bool = False
    tz_offset_hours: float = 0.0
    enabled: bool = True

    def in_quiet(self, when: datetime) -> bool:
        local = when.astimezone(timezone.utc) + timedelta(hours=self.tz_offset_hours)
        if self.weekend_mute and local.weekday() >= 5:
            return True
        if self.quiet_start is None or self.quiet_end is None or self.quiet_start == self.quiet_end:
            return False
        h = local.hour
        if self.quiet_start < self.quiet_end:
            return self.quiet_start <= h < self.quiet_end
        return h >= self.quiet_start or h < self.quiet_end  # window crosses midnight


#: Seconds a connection waits for a lock held by another writer (collection
#: round, import) before giving up; the default 5 s turned into a 500 under a
#: long import.
BUSY_TIMEOUT_SECONDS = 15.0


def open_connection(db_path: str) -> sqlite3.Connection:
    """The one way every module opens the database: busy timeout, WAL where the
    file system allows it (readers never block the writer), rows by name."""
    conn = sqlite3.connect(db_path, timeout=BUSY_TIMEOUT_SECONDS)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.DatabaseError:  # read-only mount, odd file systems: the default journal still works
        pass
    return conn


def _migrate_alert_rules(conn: sqlite3.Connection) -> None:
    """v0.2 alert_rules pinned payload_format to json|slack with a CHECK
    constraint and had no secret column; SQLite cannot drop a CHECK in
    place, so the table is rebuilt once, keeping every row."""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='alert_rules'").fetchone()
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(alert_rules)").fetchall()]
    if row and ("IN ('json', 'slack')" in row["sql"] or "secret" not in cols):
        keep = ", ".join(c for c in cols if c != "secret")
        ddl = SCHEMA.split("CREATE TABLE IF NOT EXISTS alert_rules")[1].split(";")[0]
        conn.executescript(
            "BEGIN;"
            "ALTER TABLE alert_rules RENAME TO alert_rules_v02;"
            f"CREATE TABLE alert_rules{ddl};"
            f"INSERT INTO alert_rules ({keep}) SELECT {keep} FROM alert_rules_v02;"
            "DROP TABLE alert_rules_v02;"
            "COMMIT;")


#: Ordered schema migrations: (version reached, step). `PRAGMA user_version`
#: records how far a database has come, so an upgrade knows exactly which
#: steps still apply and a backup can be told apart from a newer one.
#: Baseline tables are created with CREATE TABLE IF NOT EXISTS before any step.
#: The hash a chain starts from (the "previous hash" of the first entry).
AUDIT_GENESIS = "0" * 64


def audit_hash(prev_hash: str, at: str, actor: str, action: str, detail: str) -> str:
    """SHA-256 over the previous entry's hash and this entry's fields (canonical JSON)."""
    import hashlib

    body = json.dumps([prev_hash, at, actor, action, detail], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _migrate_audit_chain(conn: sqlite3.Connection) -> None:
    """Add prev_hash/hash to audit_log and chain the existing rows in id order."""
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(audit_log)").fetchall()]
    for col in ("prev_hash", "hash"):
        if col not in cols:
            conn.execute(f"ALTER TABLE audit_log ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
    prev = AUDIT_GENESIS
    for row in conn.execute("SELECT id, at, actor, action, detail, hash FROM audit_log ORDER BY id").fetchall():
        if row["hash"]:
            prev = row["hash"]
            continue
        h = audit_hash(prev, row["at"], row["actor"], row["action"], row["detail"])
        conn.execute("UPDATE audit_log SET prev_hash = ?, hash = ? WHERE id = ?", (prev, h, row["id"]))
        prev = h
    conn.commit()


def _migrate_session_epoch(conn: sqlite3.Connection) -> None:
    from .accounts import add_session_epoch

    add_session_epoch(conn)


MIGRATIONS: list[tuple[int, Callable[[sqlite3.Connection], None]]] = [
    (1, _migrate_alert_rules),
    (2, _migrate_session_epoch),  # users.session_epoch: revocable sessions
    (3, _migrate_audit_chain),  # audit_log.prev_hash/hash: tamper-evident audit trail
]
SCHEMA_VERSION = MIGRATIONS[-1][0]


def schema_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


class Workspace:
    def __init__(self, db_path: str) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = open_connection(db_path)
        self.conn.executescript(SCHEMA)
        self.conn.executescript(ACCOUNTS_SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        """Apply every MIGRATIONS step the database has not seen (by user_version)."""
        version = schema_version(self.conn)
        for target, step in MIGRATIONS:
            if version < target:
                step(self.conn)
                self.conn.execute(f"PRAGMA user_version = {int(target)}")
                self.conn.commit()
                version = target

    def close(self) -> None:
        self.conn.close()

    # ---- subscriptions ------------------------------------------------
    @staticmethod
    def _sub(row: sqlite3.Row) -> Subscription:
        return Subscription(
            id=row["id"], name=row["name"],
            any_terms=json.loads(row["any_terms"]), all_terms=json.loads(row["all_terms"]),
            exclude_terms=json.loads(row["exclude_terms"]), sources=json.loads(row["sources"]),
        )

    def subscriptions(self) -> list[Subscription]:
        rows = self.conn.execute("SELECT * FROM subscriptions ORDER BY name COLLATE NOCASE").fetchall()
        return [self._sub(r) for r in rows]

    def subscription(self, sub_id: int) -> Subscription | None:
        row = self.conn.execute("SELECT * FROM subscriptions WHERE id = ?", (sub_id,)).fetchone()
        return self._sub(row) if row else None

    def save_subscription(self, sub: Subscription) -> Subscription:
        if not sub.name.strip():
            raise ValueError("subscription name is required")
        if not (sub.any_terms or sub.all_terms):
            raise ValueError("a subscription needs at least one term to match")
        data = (sub.name.strip(), json.dumps(sub.any_terms, ensure_ascii=False),
                json.dumps(sub.all_terms, ensure_ascii=False),
                json.dumps(sub.exclude_terms, ensure_ascii=False),
                json.dumps(sub.sources, ensure_ascii=False))
        now = _now()
        if sub.id is None:
            cur = self.conn.execute(
                "INSERT INTO subscriptions (name, any_terms, all_terms, exclude_terms, sources,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)", data + (now, now))
            sub.id = cur.lastrowid
        else:
            self.conn.execute(
                "UPDATE subscriptions SET name=?, any_terms=?, all_terms=?, exclude_terms=?,"
                " sources=?, updated_at=? WHERE id=?", data + (now, sub.id))
        self.conn.commit()
        return sub

    def delete_subscription(self, sub_id: int) -> None:
        self.conn.execute("DELETE FROM subscriptions WHERE id = ?", (sub_id,))
        self.conn.execute("DELETE FROM alert_rules WHERE subscription_id = ?", (sub_id,))
        self.conn.commit()

    # ---- mutes --------------------------------------------------------
    def mutes(self) -> Mutes:
        rows = self.conn.execute("SELECT kind, value FROM mutes ORDER BY value").fetchall()
        return Mutes(authors={r["value"].lower() for r in rows if r["kind"] == "author"},
                     terms=[r["value"] for r in rows if r["kind"] == "term"])

    def mute_rows(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT id, kind, value, created_at FROM mutes ORDER BY kind, value").fetchall()]

    def add_mute(self, kind: str, value: str) -> None:
        value = value.strip()
        if kind not in ("author", "term") or not value:
            raise ValueError("mute needs kind author|term and a value")
        self.conn.execute("INSERT OR IGNORE INTO mutes (kind, value, created_at) VALUES (?, ?, ?)",
                          (kind, value, _now()))
        self.conn.commit()

    def remove_mute(self, mute_id: int) -> None:
        self.conn.execute("DELETE FROM mutes WHERE id = ?", (mute_id,))
        self.conn.commit()

    # ---- saved views (named mention filters) --------------------------
    #: The mention filters a view may keep; anything else in a form is dropped.
    VIEW_PARAMS = ("q", "src", "pol", "window", "sub", "status")

    def saved_views(self) -> list[dict]:
        return [{"id": r["id"], "name": r["name"], "params": json.loads(r["params"])}
                for r in self.conn.execute("SELECT * FROM saved_views ORDER BY name").fetchall()]

    def save_view(self, name: str, params: dict) -> None:
        """Create or replace the view called `name` (the same name updates it)."""
        name = " ".join(name.split())[:60]
        kept = {k: str(v)[:200] for k, v in params.items() if k in self.VIEW_PARAMS and v not in (None, "")}
        if not name:
            raise ValueError("a view needs a name")
        if not kept:
            raise ValueError("nothing to save: pick a search or filter first")
        self.conn.execute(
            "INSERT INTO saved_views (name, params, created_at) VALUES (?, ?, ?)"
            " ON CONFLICT(name) DO UPDATE SET params = excluded.params",
            (name, json.dumps(kept, ensure_ascii=False), _now()))
        self.conn.commit()

    def delete_view(self, view_id: int) -> None:
        self.conn.execute("DELETE FROM saved_views WHERE id = ?", (view_id,))
        self.conn.commit()

    # ---- triage -------------------------------------------------------
    def triage_map(self) -> dict[str, dict]:
        return {
            r["item_key"]: {"status": r["status"], "tags": json.loads(r["tags"]),
                            "note": r["note"], "updated_at": r["updated_at"]}
            for r in self.conn.execute("SELECT * FROM triage").fetchall()
        }

    def set_triage(self, key: str, status: str | None = None, tags: list[str] | None = None,
                   note: str | None = None) -> dict:
        """Upsert; fields left None keep their stored value. Status 'new' clears the row."""
        if status == "new":
            self.conn.execute("DELETE FROM triage WHERE item_key = ?", (key,))
            self.conn.commit()
            return {"item_key": key, "status": "new", "tags": [], "note": ""}
        if status is not None and status not in TRIAGE_STATUSES:
            raise ValueError(f"status must be one of new, {', '.join(TRIAGE_STATUSES)}")
        cur = self.triage_map().get(key, {"status": "todo", "tags": [], "note": ""})
        row = {
            "status": status or cur["status"],
            "tags": tags if tags is not None else cur["tags"],
            "note": note if note is not None else cur["note"],
        }
        self.conn.execute(
            "INSERT INTO triage (item_key, status, tags, note, updated_at) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(item_key) DO UPDATE SET status=excluded.status, tags=excluded.tags,"
            " note=excluded.note, updated_at=excluded.updated_at",
            (key, row["status"], json.dumps(row["tags"], ensure_ascii=False), row["note"], _now()))
        self.conn.commit()
        return {"item_key": key, **row}

    # ---- alert rules & log -------------------------------------------
    @staticmethod
    def _rule(row: sqlite3.Row) -> AlertRule:
        return AlertRule(
            id=row["id"], subscription_id=row["subscription_id"], min_level=row["min_level"],
            webhook_url=row["webhook_url"], payload_format=row["payload_format"],
            secret=row["secret"], quiet_start=row["quiet_start"], quiet_end=row["quiet_end"],
            weekend_mute=bool(row["weekend_mute"]), tz_offset_hours=row["tz_offset_hours"],
            enabled=bool(row["enabled"]),
        )

    def alert_rules(self) -> list[AlertRule]:
        return [self._rule(r) for r in self.conn.execute(
            "SELECT * FROM alert_rules ORDER BY id").fetchall()]

    def save_alert_rule(self, rule: AlertRule) -> AlertRule:
        if rule.min_level not in LEVELS:
            raise ValueError(f"min_level must be one of {', '.join(LEVELS)}")
        if rule.payload_format not in PAYLOAD_FORMATS:
            raise ValueError(f"payload_format must be one of {', '.join(PAYLOAD_FORMATS)}")
        for h in (rule.quiet_start, rule.quiet_end):
            if h is not None and not 0 <= h <= 23:
                raise ValueError("quiet hours are 0-23")
        data = (rule.subscription_id, rule.min_level, rule.webhook_url.strip(), rule.payload_format,
                rule.secret.strip(), rule.quiet_start, rule.quiet_end, int(rule.weekend_mute), rule.tz_offset_hours,
                int(rule.enabled), _now())
        if rule.id is None:
            cur = self.conn.execute(
                "INSERT INTO alert_rules (subscription_id, min_level, webhook_url, payload_format,"
                " secret, quiet_start, quiet_end, weekend_mute, tz_offset_hours, enabled, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", data)
            rule.id = cur.lastrowid
        else:
            self.conn.execute(
                "UPDATE alert_rules SET subscription_id=?, min_level=?, webhook_url=?,"
                " payload_format=?, secret=?, quiet_start=?, quiet_end=?, weekend_mute=?, tz_offset_hours=?,"
                " enabled=?, updated_at=? WHERE id=?", data + (rule.id,))
        self.conn.commit()
        return rule

    def delete_alert_rule(self, rule_id: int) -> None:
        self.conn.execute("DELETE FROM alert_rules WHERE id = ?", (rule_id,))
        self.conn.commit()

    def log_alert(self, rule_id: int, subscription_id: int | None, scope: str, level: str,
                  outcome: str, detail: str = "", when: datetime | None = None) -> None:
        self.conn.execute(
            "INSERT INTO alert_log (rule_id, subscription_id, scope, level, outcome, detail,"
            " fired_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (rule_id, subscription_id, scope, level, outcome, detail,
             (when or datetime.now(timezone.utc)).isoformat()))
        self.conn.commit()

    def alert_log(self, limit: int = 50) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM alert_log ORDER BY fired_at DESC, id DESC LIMIT ?", (limit,)).fetchall()]

    def alert_rule(self, rule_id: int) -> AlertRule | None:
        row = self.conn.execute("SELECT * FROM alert_rules WHERE id = ?", (rule_id,)).fetchone()
        return self._rule(row) if row else None

    def last_delivered(self, rule_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM alert_log WHERE rule_id = ? AND outcome = 'delivered'"
            " ORDER BY fired_at DESC, id DESC LIMIT 1", (rule_id,)).fetchone()
        return dict(row) if row else None

    # ---- annotations --------------------------------------------------
    def annotations(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT id, day, label FROM annotations ORDER BY day").fetchall()]

    def add_annotation(self, day: str, label: str) -> None:
        date.fromisoformat(day)  # raises ValueError on a bad date
        if not label.strip():
            raise ValueError("annotation label is required")
        self.conn.execute("INSERT INTO annotations (day, label, created_at) VALUES (?, ?, ?)",
                          (day, label.strip(), _now()))
        self.conn.commit()

    def remove_annotation(self, ann_id: int) -> None:
        self.conn.execute("DELETE FROM annotations WHERE id = ?", (ann_id,))
        self.conn.commit()

    # ---- settings -------------------------------------------------------
    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, value, _now()))
        self.conn.commit()

    # ---- sources ----------------------------------------------------------
    def source_switches(self) -> dict[str, bool]:
        return {r["name"]: bool(r["enabled"]) for r in self.conn.execute(
            "SELECT name, enabled FROM source_settings").fetchall()}

    def set_source_enabled(self, name: str, enabled: bool) -> None:
        self.conn.execute(
            "INSERT INTO source_settings (name, enabled, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(name) DO UPDATE SET enabled=excluded.enabled, updated_at=excluded.updated_at",
            (name, int(enabled), _now()))
        self.conn.commit()

    def enabled_sources(self, available: list[str], defaults: set[str]) -> list[str]:
        """Operator switch if set, else the default set."""
        switches = self.source_switches()
        return [n for n in available if switches.get(n, n in defaults)]

    def log_collection_run(self, source: str, keyword: str, fetched: int, inserted: int,
                           error: str, started: datetime) -> None:
        self.conn.execute(
            "INSERT INTO collection_runs (source, keyword, fetched, inserted, error, started_at, finished_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (source, keyword, fetched, inserted, error, started.isoformat(), _now()))
        self.conn.commit()

    def collection_runs(self, limit: int = 50) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM collection_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]

    # ---- accounts -------------------------------------------------------------
    def accounts(self):
        from .accounts import Accounts

        return Accounts(self.conn)

    # ---- audit --------------------------------------------------------------
    def audit(self, actor: str, action: str, detail: str = "") -> None:
        """Append one entry, chained to the previous one by hash.

        BEGIN IMMEDIATE takes the write lock before the head is read, so two
        processes (dashboard, CLI, scheduler, MCP) can never chain to the same
        head and fork the log.
        """
        detail = detail[:500]
        at = _now()
        self.conn.commit()  # close any implicit transaction before taking the write lock
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self.conn.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
            prev = (row["hash"] if row and row["hash"] else AUDIT_GENESIS)
            self.conn.execute(
                "INSERT INTO audit_log (at, actor, action, detail, prev_hash, hash) VALUES (?, ?, ?, ?, ?, ?)",
                (at, actor, action, detail, prev, audit_hash(prev, at, actor, action, detail)))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def audit_head(self) -> dict | None:
        """The newest entry's id, time and hash: what to copy somewhere outside this database
        (a daily anchor) so a rewrite of the whole chain is detectable too."""
        row = self.conn.execute("SELECT id, at, hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    def verify_audit(self) -> dict:
        """Recompute the chain. {"ok", "entries", "first_bad_id", "reason"}."""
        prev = AUDIT_GENESIS
        n = 0
        for row in self.conn.execute(
                "SELECT id, at, actor, action, detail, prev_hash, hash FROM audit_log ORDER BY id").fetchall():
            n += 1
            if row["prev_hash"] != prev:
                return {"ok": False, "entries": n, "first_bad_id": row["id"],
                        "reason": "an entry before this one was removed or changed"}
            if row["hash"] != audit_hash(prev, row["at"], row["actor"], row["action"], row["detail"]):
                return {"ok": False, "entries": n, "first_bad_id": row["id"], "reason": "this entry was edited"}
            prev = row["hash"]
        return {"ok": True, "entries": n, "first_bad_id": None, "reason": ""}

    def audit_for(self, fragment: str, limit: int = 50) -> list[dict]:
        """Audit entries whose detail contains `fragment` (e.g. one mention's key=...)."""
        like = "%" + fragment.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM audit_log WHERE detail LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT ?",
            (like, limit)).fetchall()]

    def audit_log(self, limit: int = 100) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]

    # ---- retention ------------------------------------------------------------
    def prune(self, days: int) -> int:
        """Delete mentions published (or, if undated, fetched) more than `days` ago.

        Triage records and full-text rows of deleted mentions go too.
        Returns the number of mentions deleted.
        """
        if days < 1:
            raise ValueError("retention must be at least 1 day")
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        has_items = self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'").fetchone()
        if not has_items:
            return 0
        keys = [r[0] for r in self.conn.execute(
            "SELECT source || ':' || external_id FROM items"
            " WHERE COALESCE(published_at, fetched_at) < ?", (cutoff,)).fetchall()]
        self.conn.execute("DELETE FROM items WHERE COALESCE(published_at, fetched_at) < ?", (cutoff,))
        self.conn.executemany("DELETE FROM triage WHERE item_key = ?", [(k,) for k in keys])
        has_fts = self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='items_fts'").fetchone()
        if has_fts:
            self.conn.executemany("DELETE FROM items_fts WHERE item_key = ?", [(k,) for k in keys])
        self.conn.commit()
        return len(keys)
