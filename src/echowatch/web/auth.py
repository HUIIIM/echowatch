"""Who is asking, and may they? (sessions, tokens, roles)

Four ways a request is identified:

    open     no accounts and no ECHOWATCH_PASSWORD: a local single-user
             install; everyone is admin (bind to 127.0.0.1 - the default)
    session  signed cookie naming a user (email + password sign-in)
    shared   signed cookie from the legacy shared ECHOWATCH_PASSWORD;
             acts as admin, audited as "shared-password". Its signing key
             is derived from the current password and a shared epoch, so a
             password change or a shared sign-out ends every such session
    token    Authorization: Bearer ew_... (or X-API-Key) - a personal API
             token; a read-scoped token is capped at viewer

Once the first account exists, sign-in is required for everything but
PUBLIC_PATHS. Every request re-checks the user row, so disabling a person
ends their sessions and tokens immediately.

Route permissions (required_role): GET needs viewer; any write needs
editor; ADMIN_PATHS need admin; SELF_SERVICE paths (sign-out, a person's
own tokens) need only a signed-in identity.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass

from ..accounts import SHARED_ADMIN, Token, User, effective_role, role_at_least

SESSION_COOKIE = "ew_session"
SESSION_HOURS = 12

#: Reachable without signing in (probes, the sign-in page, static assets, API docs).
PUBLIC_PATHS = ("/healthz", "/version", "/login", "/static/", "/api/v1/openapi.json", "/api/docs")

#: Admin only: people, full-database export, irreversible purges, the audit log
#: (it names every person and what they did).
ADMIN_PATHS = ("/backup.db", "/retention/prune", "/users/", "/api/v1/users", "/api/v1/audit")

#: Any signed-in identity, whatever its role: sign out, manage one's own tokens.
SELF_SERVICE = ("/logout", "/tokens/create", "/tokens/revoke")

WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")


def make_session(secret: bytes, now: float | None = None, user_id: int = 0, epoch: int = 0) -> str:
    """'<user id>.<epoch>.<expiry>.<hmac>' - user 0 is the legacy shared password.

    The epoch is the user's session_epoch at sign-in; signing out or changing
    the password bumps it, so every cookie signed before stops working.
    """
    expiry = str(int((now or time.time()) + SESSION_HOURS * 3600))
    body = f"{int(user_id)}.{int(epoch)}.{expiry}"
    sig = hmac.new(secret, body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def parse_session(token: str, secret: bytes, now: float | None = None) -> tuple[int, int] | None:
    """(user id, epoch) of a valid, unexpired session cookie; None otherwise."""
    parts = (token or "").split(".")
    if len(parts) != 4 or not all(p.isdigit() for p in parts[:3]) or not parts[3]:
        return None
    body = ".".join(parts[:3])
    good = hmac.new(secret, body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(parts[3], good) or int(parts[2]) <= (now or time.time()):
        return None
    return int(parts[0]), int(parts[1])


def shared_session_key(secret: bytes, password: str, epoch: int = 0) -> bytes:
    """Signing key for shared-password (user 0) cookies.

    Derived from the install secret, the current ECHOWATCH_PASSWORD and the
    shared session epoch, so changing the password or signing the shared
    identity out (which bumps the epoch) invalidates every shared cookie issued
    before. Account cookies keep using the install secret plus their own epoch.
    """
    material = f"shared-session|{int(epoch)}|{password}".encode()
    return hmac.new(secret, material, hashlib.sha256).digest()


def session_user_id(token: str, secret: bytes, now: float | None = None) -> int | None:
    found = parse_session(token, secret, now)
    return found[0] if found else None


def valid_session(token: str, secret: bytes, now: float | None = None) -> bool:
    return session_user_id(token, secret, now) is not None


@dataclass
class Identity:
    via: str  # open | session | shared | token
    role: str
    user: User | None = None
    token: Token | None = None

    @property
    def actor(self) -> str:
        """The name the audit log records."""
        if self.user is not None:
            return self.user.label + (" (token)" if self.via == "token" else "")
        return "dashboard"

    @property
    def signed_in(self) -> bool:
        return self.via != "open"


OPEN = Identity(via="open", role="admin")


def bearer(headers: dict) -> str:
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return headers.get("x-api-key", "").strip()


def identify(accounts, headers: dict, cookie: str, secret: bytes, shared_password: str) -> Identity | None:
    """Resolve the caller; None when nothing valid was presented."""
    presented = bearer(headers)
    if presented:
        found = accounts.resolve_token(presented)
        if found is None:
            return None
        user, token = found
        return Identity(via="token", role=effective_role(user, token), user=user, token=token)
    if not cookie or not secret:
        return None
    if cookie.startswith("0."):
        # Shared password: valid only while it is still the configured password and
        # the shared identity has not signed out since (the key covers both).
        if not shared_password:
            return None
        key = shared_session_key(secret, shared_password, accounts.shared_session_epoch())
        found = parse_session(cookie, key)
        return Identity(via="shared", role="admin", user=SHARED_ADMIN) if found and found[0] == 0 else None
    found = parse_session(cookie, secret)
    if found is None:
        return None
    uid, epoch = found
    if uid == 0:  # a user-0 cookie signed with the bare install secret is never accepted
        return None
    user = accounts.get(uid)
    if user is None or user.disabled or user.session_epoch != epoch:  # signed out / password changed since
        return None
    return Identity(via="session", role=user.role, user=user)


def required_role(method: str, path: str) -> str | None:
    """Least role a request needs; None = any signed-in identity."""
    if path.startswith(ADMIN_PATHS):
        return "admin"
    if path in SELF_SERVICE:
        return None
    if method.upper() in WRITE_METHODS:
        return "editor"
    return "viewer"


def allowed(identity: Identity, method: str, path: str) -> bool:
    need = required_role(method, path)
    return need is None or role_at_least(identity.role, need)
