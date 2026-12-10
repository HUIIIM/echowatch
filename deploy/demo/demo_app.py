"""EC2 public-demo launcher: sandbox dispatcher only.

The repo image's default CMD (`echowatch serve`) runs ONE shared database
plus the built-in scheduler; ECHOWATCH_SANDBOX=1 on that path only flips
the write gate, it does not give visitors private copies. The dispatcher
is wired up only in api/index.py (Vercel), which is not in the image.

This launcher is the container-host equivalent, minus the Vercel deploy
paths (/_demo/*): snapshot in read-only, private copies under
ECHOWATCH_SANDBOX_ROOT, no scheduler, no accounts, no keys.

Two deliberate choices:
- Host allowlist middleware: SandboxDispatcher builds apps with
  allowed_hosts=None (check skipped); on EC2 we enforce loopback +
  ECHOWATCH_ALLOWED_HOSTS ourselves.
- Single process, hard constraint: box table and every rate limiter live
  in process memory. N workers = caps x N and one cookie landing on
  different workers sees different boxes. uvicorn.run(app-object) is
  single-process by construction; never add --workers or replicas.
- uvicorn proxy_headers=False: the app keys rate limits on
  X-Forwarded-For itself (ECHOWATCH_PROXY_HOPS); uvicorn rewriting the
  client from the same header would double-process it. Cookie Secure
  still works: the dispatcher reads x-forwarded-proto directly.
"""

from __future__ import annotations

import os
import sys
from urllib.parse import urlsplit

SNAPSHOT = os.environ.get("ECHOWATCH_SNAPSHOT_PATH", "/app/snapshot/demo.db")
ROOT = os.environ.get("ECHOWATCH_SANDBOX_ROOT", "/sandbox")
CONFIGS = os.environ.get("ECHOWATCH_CONFIGS", "/app/configs")
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def _allowed() -> set[str]:
    names = set(LOOPBACK)
    names.update(
        h.strip().lower()
        for h in os.environ.get("ECHOWATCH_ALLOWED_HOSTS", "").split(",")
        if h.strip()
    )
    return names


class HostGate:
    def __init__(self, app, allowed: set[str]):
        self.app = app
        self.allowed = allowed

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                       for k, v in scope.get("headers", [])}
            name = (urlsplit("//" + headers.get("host", "").strip()).hostname or "").lower()
            if name not in self.allowed:
                await send({"type": "http.response.start", "status": 421,
                            "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
                await send({"type": "http.response.body", "body": b"unknown host\n"})
                return
        await self.app(scope, receive, send)


def build():
    if os.environ.get("ECHOWATCH_SANDBOX", "").strip().lower() not in ("1", "true", "yes", "on"):
        sys.exit("refusing to start: ECHOWATCH_SANDBOX must be 1 for the public demo")
    if not os.environ.get("ECHOWATCH_SESSION_SECRET"):
        sys.exit("refusing to start: ECHOWATCH_SESSION_SECRET unset "
                 "(pseudonym salt would fall back to a hardcoded value)")
    if not os.path.isfile(SNAPSHOT):
        sys.exit(f"refusing to start: no snapshot at {SNAPSHOT} (run rebuild-snapshot.sh first)")
    from echowatch.web.sandbox import SandboxDispatcher

    return HostGate(SandboxDispatcher(SNAPSHOT, ROOT, CONFIGS), _allowed())


app = build()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8321, proxy_headers=False, log_config=None)
