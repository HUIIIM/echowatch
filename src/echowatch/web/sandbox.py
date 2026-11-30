"""Sandbox demo: every visitor gets a private copy of the demo snapshot.

ECHOWATCH_SANDBOX=1 makes the public demo hands-on. One shared database
would let each visitor see (and vandalize) what the others typed, so this
ASGI dispatcher keys a copy of the snapshot to a random cookie and serves
it with its own app instance. Copies live under one root folder, the
oldest are dropped past a cap, and a copy idle for longer than its
lifetime starts over from the snapshot. POST /sandbox/reset starts over
on request. What a sandbox app may do is decided by the app itself
(SANDBOX_CLOSED in web/app.py): nothing that leaves the box.

Disk is the scarce resource (a serverless /tmp is a few hundred MB and the
snapshot grows every day), so:

- A private copy starts with the visitor's first write. Until then, and for
  crawlers and probes that never keep a cookie, pages come from one shared
  pristine copy: reading never costs a copy.
- Copies are capped by a disk budget (ECHOWATCH_SANDBOX_DISK_MB) as well as
  by count, and one client address may start BOXES_PER_HOUR an hour.
- A copy that cannot be made (disk full) frees the oldest copies and tries
  once more; if that fails too, reads keep working from the pristine copy
  and the write is refused with a 503, instead of the whole site failing.

    from echowatch.web.sandbox import SandboxDispatcher
    app = SandboxDispatcher("demo.db", "/tmp/echowatch-sandbox", "configs")
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import time
from collections import OrderedDict
from http.cookies import SimpleCookie
from pathlib import Path

COOKIE = "ew_sandbox"
_ID = re.compile(r"^[0-9a-f]{32}$")
PRISTINE = "_pristine"  # never matches _ID, so never a visitor's box and never dropped
#: New private copies one client address may start per hour.
BOXES_PER_HOUR = 10
#: Disk the private copies may use together, in MB, unless ECHOWATCH_SANDBOX_DISK_MB says otherwise.
DEFAULT_DISK_MB = 256


def _disk_budget_bytes() -> int:
    try:
        return max(1, int(os.environ.get("ECHOWATCH_SANDBOX_DISK_MB", DEFAULT_DISK_MB))) * 1024 * 1024
    except ValueError:
        return DEFAULT_DISK_MB * 1024 * 1024


def _tree_bytes(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    if path.is_dir():
        return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    return 0


class SandboxFull(Exception):
    """No private copy could be made, even after freeing the oldest ones."""


class SandboxDispatcher:
    """ASGI app routing each visitor to their own copy of the snapshot."""

    def __init__(self, snapshot: str, root: str, config_dir: str = "configs",
                 max_boxes: int = 40, idle_hours: float = 6.0) -> None:
        self.snapshot = Path(snapshot)
        self.root = Path(root)
        self.config_dir = config_dir
        self.idle_seconds = idle_hours * 3600
        self.boxes: OrderedDict[str, tuple[object, float]] = OrderedDict()  # id -> (app, last used)
        self.root.mkdir(parents=True, exist_ok=True)
        # A copy is the database plus its briefs; the cap is whichever is lower: the count, or what fits the budget.
        copy_bytes = _tree_bytes(self.snapshot) + _tree_bytes(self.snapshot.parent / "briefs")
        self.max_boxes = max(1, min(max_boxes, _disk_budget_bytes() // max(copy_bytes, 1)))
        self._pristine = None
        from .app import RateLimiter

        self._new_boxes = RateLimiter(BOXES_PER_HOUR, window=3600)

    # ---- boxes -----------------------------------------------------------------

    def _create(self, box: str):
        from .app import create_app

        folder = self.root / box
        shutil.rmtree(folder, ignore_errors=True)
        try:
            folder.mkdir(parents=True)
            if self.snapshot.exists():
                shutil.copyfile(self.snapshot, folder / "echowatch.db")
            briefs = self.snapshot.parent / "briefs"
            if briefs.is_dir():
                shutil.copytree(briefs, folder / "briefs")
        except OSError:
            shutil.rmtree(folder, ignore_errors=True)  # never leave a half copy behind
            raise
        return create_app(str(folder / "echowatch.db"), config_dir=self.config_dir)

    def _drop(self, box: str) -> None:
        self.boxes.pop(box, None)
        shutil.rmtree(self.root / box, ignore_errors=True)

    def pristine(self):
        """The shared copy serving reads for visitors who have not written anything yet."""
        if self._pristine is None:
            try:
                self._pristine = self._create(PRISTINE)
            except OSError:
                for old in list(self.boxes):  # make room: visitors' copies are worth less than the site
                    self._drop(old)
                self._pristine = self._create(PRISTINE)
        return self._pristine

    def app_for(self, box: str | None, now: float | None = None) -> tuple[str, object, bool]:
        """(box id, its app, whether the visitor needs a new cookie). Raises SandboxFull when no copy fits."""
        now = time.time() if now is None else now
        for old, (_, used) in list(self.boxes.items()):
            if now - used > self.idle_seconds:
                self._drop(old)
        fresh = box is None or not _ID.match(box)
        key: str = secrets.token_hex(16) if fresh or box is None else box
        if key not in self.boxes:
            while len(self.boxes) >= self.max_boxes:
                self._drop(next(iter(self.boxes)))
            try:
                app = self._create(key)
            except OSError:
                # disk full: free the older half of the copies and try once more
                for old in list(self.boxes)[: max(1, len(self.boxes) // 2)]:
                    self._drop(old)
                try:
                    app = self._create(key)
                except OSError as exc:
                    raise SandboxFull(str(exc)) from exc
            self.boxes[key] = (app, now)
        app, _ = self.boxes[key]
        self.boxes[key] = (app, now)
        self.boxes.move_to_end(key)
        return key, app, fresh

    def reset(self, box: str | None) -> None:
        if box and _ID.match(box):
            self._drop(box)

    # ---- ASGI ------------------------------------------------------------------

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return  # lifespan and websockets: nothing to start
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        jar = SimpleCookie()
        try:
            jar.load(headers.get("cookie", ""))
        except Exception:  # noqa: BLE001 - a malformed cookie header just means "no box yet"
            pass
        box = jar[COOKIE].value if COOKIE in jar else None
        secure = scope.get("scheme") == "https" or headers.get("x-forwarded-proto") == "https"

        if scope["path"] == "/sandbox/reset" and scope["method"] == "POST":
            host = headers.get("host", "")
            origin = headers.get("origin") or headers.get("referer", "")
            if origin and host and f"//{host}" not in origin:
                await _plain(send, 403, b"cross-site form post rejected")
                return
            self.reset(box)
            # a fresh id; the copy itself starts with the next write
            await send({"type": "http.response.start", "status": 303,
                        "headers": [(b"location", b"/?msg=sandbox%3A+reset"),
                                    _cookie(secrets.token_hex(16), secure, self.idle_seconds)]})
            await send({"type": "http.response.body", "body": b""})
            return

        if box not in self.boxes and scope["method"] in ("GET", "HEAD"):
            # reading only: the shared pristine copy; the private one starts with the first write
            fresh = box is None or not _ID.match(box)
            if fresh or box is None:
                box = secrets.token_hex(16)
            try:
                app = self.pristine()
            except OSError:
                await _plain(send, 503, b"the demo is out of disk space - try again in a few minutes")
                return
        else:
            if box not in self.boxes:
                from .app import client_key

                client = scope.get("client") or ("", 0)
                if not self._new_boxes.allow(client_key(headers, client[0])):
                    await _plain(send, 429, b"too many new sandboxes from this address - try again later")
                    return
            try:
                box, app, fresh = self.app_for(box)
            except SandboxFull:
                await _plain(send, 503, b"the demo is full right now - your change was not saved; "
                                        b"try again in a few minutes")
                return
        if not fresh:
            await app(scope, receive, send)
            return

        async def send_with_cookie(message):
            if message["type"] == "http.response.start":
                message = dict(message, headers=list(message.get("headers", [])) + [_cookie(box, secure, self.idle_seconds)])
            await send(message)

        await app(scope, receive, send_with_cookie)


def _cookie(box: str, secure: bool, max_age: float) -> tuple[bytes, bytes]:
    value = f"{COOKIE}={box}; Path=/; Max-Age={int(max_age)}; HttpOnly; SameSite=Lax" + ("; Secure" if secure else "")
    return b"set-cookie", value.encode()


async def _plain(send, status: int, body: bytes) -> None:
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
    await send({"type": "http.response.body", "body": body})
