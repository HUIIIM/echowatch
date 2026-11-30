"""Accounts: people, roles and API tokens (the multi-user foundation).

Three roles, least to most:

    viewer  read every page, export CSV; change nothing
    editor  everything a viewer can, plus every workspace write
            (subscriptions, triage, mutes, alert rules, sources, briefs...)
    admin   everything, plus people, other people's tokens, retention
            purges and full database backups

Passwords are stored as scrypt hashes (stdlib hashlib, per-user salt).
API tokens are shown once at creation and stored only as a SHA-256
hash; a token carries its owner's role, optionally capped to read-only
(scope "read"). Disabling a person stops their sessions and tokens at
once, because both are checked against the users table on every request.

Pure stdlib. Tables live in the workspace database (same backup).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone

ROLES = ("viewer", "editor", "admin")  # low -> high
TOKEN_SCOPES = ("read", "write")
TOKEN_PREFIX = "ew_"
MIN_PASSWORD = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'viewer',
    password_hash TEXT NOT NULL DEFAULT '',
    disabled INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    session_epoch INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS api_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    prefix TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    scope TEXT NOT NULL DEFAULT 'read',
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    revoked INTEGER NOT NULL DEFAULT 0
);
"""

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def role_at_least(role: str, needed: str) -> bool:
    return role in ROLES and ROLES.index(role) >= ROLES.index(needed)


# ---- passwords ---------------------------------------------------------------

def hash_password(password: str) -> str:
    """scrypt$<n>$<r>$<p>$<salt hex>$<hash hex>."""
    n, r, p = 2**14, 8, 1
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
    except ValueError:
        return False
    if algo != "scrypt":
        return False
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                         dklen=len(bytes.fromhex(digest)))
    return hmac.compare_digest(got.hex(), digest)


def _validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"password must be at least {MIN_PASSWORD} characters")


# ---- records -----------------------------------------------------------------

@dataclass
class User:
    id: int
    email: str
    name: str
    role: str
    disabled: bool
    created_at: str
    last_login_at: str | None = None
    session_epoch: int = 0  # signed into the session cookie; bumping it ends every session

    @property
    def label(self) -> str:
        """How the audit log names this person."""
        return self.email

    def to_dict(self) -> dict:
        return {"id": self.id, "email": self.email, "name": self.name, "role": self.role,
                "disabled": self.disabled, "created_at": self.created_at,
                "last_login_at": self.last_login_at}


#: Stand-in identity for the legacy single shared password (ECHOWATCH_PASSWORD).
SHARED_ADMIN = User(id=0, email="shared-password", name="Shared password", role="admin",
                    disabled=False, created_at="")


@dataclass
class Token:
    id: int
    user_id: int
    name: str
    prefix: str
    scope: str
    created_at: str
    last_used_at: str | None
    revoked: bool

    def to_dict(self) -> dict:
        return {"id": self.id, "user_id": self.user_id, "name": self.name, "prefix": self.prefix,
                "scope": self.scope, "created_at": self.created_at,
                "last_used_at": self.last_used_at, "revoked": self.revoked}


def _user(row: sqlite3.Row) -> User:
    return User(id=row["id"], email=row["email"], name=row["name"], role=row["role"],
                disabled=bool(row["disabled"]), created_at=row["created_at"],
                last_login_at=row["last_login_at"],
                session_epoch=int(row["session_epoch"]) if "session_epoch" in row.keys() else 0)


def _token(row: sqlite3.Row) -> Token:
    return Token(id=row["id"], user_id=row["user_id"], name=row["name"], prefix=row["prefix"],
                 scope=row["scope"], created_at=row["created_at"], last_used_at=row["last_used_at"],
                 revoked=bool(row["revoked"]))


class Accounts:
    """Users and tokens over an open workspace connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        add_session_epoch(self.conn)

    # users
    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def users(self) -> list[User]:
        return [_user(r) for r in self.conn.execute("SELECT * FROM users ORDER BY email").fetchall()]

    def get(self, user_id: int) -> User | None:
        row = self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _user(row) if row else None

    def by_email(self, email: str) -> User | None:
        row = self.conn.execute("SELECT * FROM users WHERE email = ?", (email.strip(),)).fetchone()
        return _user(row) if row else None

    def create(self, email: str, password: str, role: str = "viewer", name: str = "") -> User:
        email = email.strip()
        if not _EMAIL.match(email):
            raise ValueError("a valid email is required")
        if role not in ROLES:
            raise ValueError(f"role must be one of {', '.join(ROLES)}")
        _validate_password(password)
        try:
            cur = self.conn.execute(
                "INSERT INTO users (email, name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                (email, name.strip(), role, hash_password(password), _now()))
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"{email} already has an account") from exc
        self.conn.commit()
        return self._must(int(cur.lastrowid or 0))

    def _must(self, user_id: int) -> User:
        user = self.get(user_id)
        if user is None:  # pragma: no cover - the row was just written
            raise ValueError(f"no user #{user_id}")
        return user

    def update(self, user_id: int, role: str | None = None, disabled: bool | None = None,
               name: str | None = None, password: str | None = None) -> User:
        user = self.get(user_id)
        if user is None:
            raise ValueError(f"no user #{user_id}")
        if role is not None and role not in ROLES:
            raise ValueError(f"role must be one of {', '.join(ROLES)}")
        demoting = (role is not None and role != "admin") or disabled
        if user.role == "admin" and not user.disabled and demoting and self._active_admins() <= 1:
            raise ValueError("cannot demote or disable the last active admin")
        if password is not None:
            _validate_password(password)
            # A new password ends every session signed with the old one.
            self.conn.execute("UPDATE users SET password_hash = ?, session_epoch = session_epoch + 1 WHERE id = ?",
                              (hash_password(password), user_id))
        if role is not None:
            self.conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
        if disabled is not None:
            self.conn.execute("UPDATE users SET disabled = ? WHERE id = ?", (int(disabled), user_id))
        if name is not None:
            self.conn.execute("UPDATE users SET name = ? WHERE id = ?", (name.strip(), user_id))
        self.conn.commit()
        return self._must(user_id)

    def shared_session_epoch(self) -> int:
        """Generation of shared-password sessions; bumped by a shared sign-out."""
        try:
            row = self.conn.execute("SELECT value FROM settings WHERE key = 'shared_session_epoch'").fetchone()
        except sqlite3.OperationalError:  # no settings table (accounts used without a workspace)
            return 0
        try:
            return int(row[0]) if row else 0
        except (TypeError, ValueError):
            return 0

    def end_shared_sessions(self) -> None:
        """Invalidate every shared-password session cookie, on every device."""
        self.conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES ('shared_session_epoch', ?, datetime('now'))"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (str(self.shared_session_epoch() + 1),))
        self.conn.commit()

    def end_sessions(self, user_id: int) -> None:
        """Invalidate every session cookie this person holds (sign-out everywhere)."""
        self.conn.execute("UPDATE users SET session_epoch = session_epoch + 1 WHERE id = ?", (user_id,))
        self.conn.commit()

    def _active_admins(self) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin' AND disabled = 0").fetchone()[0]

    def authenticate(self, email: str, password: str) -> User | None:
        row = self.conn.execute("SELECT * FROM users WHERE email = ?", (email.strip(),)).fetchone()
        if row is None:
            check_password(password, hash_password("timing-equalizer"))  # same cost either way
            return None
        if row["disabled"] or not check_password(password, row["password_hash"]):
            return None
        self.conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (_now(), row["id"]))
        self.conn.commit()
        return _user(row)

    # tokens
    def create_token(self, user_id: int, name: str, scope: str = "read") -> tuple[str, Token]:
        """Returns (plaintext token - shown once, record)."""
        if scope not in TOKEN_SCOPES:
            raise ValueError(f"scope must be one of {', '.join(TOKEN_SCOPES)}")
        if self.get(user_id) is None:
            raise ValueError(f"no user #{user_id}")
        if not name.strip():
            raise ValueError("a token needs a name (what uses it)")
        plain = TOKEN_PREFIX + secrets.token_urlsafe(32)
        cur = self.conn.execute(
            "INSERT INTO api_tokens (user_id, name, prefix, token_hash, scope, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, name.strip()[:80], plain[:10], _sha(plain), scope, _now()))
        self.conn.commit()
        row = self.conn.execute("SELECT * FROM api_tokens WHERE id = ?", (cur.lastrowid,)).fetchone()
        return plain, _token(row)

    def tokens(self, user_id: int | None = None) -> list[Token]:
        if user_id is None:
            rows = self.conn.execute("SELECT * FROM api_tokens ORDER BY id DESC").fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM api_tokens WHERE user_id = ? ORDER BY id DESC",
                                     (user_id,)).fetchall()
        return [_token(r) for r in rows]

    def get_token(self, token_id: int) -> Token | None:
        row = self.conn.execute("SELECT * FROM api_tokens WHERE id = ?", (token_id,)).fetchone()
        return _token(row) if row else None

    def revoke_token(self, token_id: int) -> None:
        self.conn.execute("UPDATE api_tokens SET revoked = 1 WHERE id = ?", (token_id,))
        self.conn.commit()

    def resolve_token(self, plain: str) -> tuple[User, Token] | None:
        """Owner and token for a presented bearer token; None if unknown, revoked or owner disabled."""
        if not plain.startswith(TOKEN_PREFIX):
            return None
        row = self.conn.execute("SELECT * FROM api_tokens WHERE token_hash = ?", (_sha(plain),)).fetchone()
        if row is None or row["revoked"]:
            return None
        user = self.get(row["user_id"])
        if user is None or user.disabled:
            return None
        self.conn.execute("UPDATE api_tokens SET last_used_at = ? WHERE id = ?", (_now(), row["id"]))
        self.conn.commit()
        return user, _token(row)


def add_session_epoch(conn: sqlite3.Connection) -> None:
    """Databases from before revocable sessions lack users.session_epoch: add it (idempotent)."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
    if cols and "session_epoch" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN session_epoch INTEGER NOT NULL DEFAULT 0")
        conn.commit()


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def effective_role(user: User, token: Token | None = None) -> str:
    """A read-scoped token caps its owner at viewer."""
    if token is not None and token.scope == "read":
        return "viewer"
    return user.role
