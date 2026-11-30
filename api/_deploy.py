"""Deployment-only paths of the Vercel demo; documented in api/index.py."""

from __future__ import annotations

import gzip
import hmac
import json
import os
import sqlite3
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs

PAGE = 2000


def _bearer_ok(scope, secret: str) -> bool:
    if len(secret) < 32:  # unset or too short to be a secret: the path does not exist
        return False
    for key, value in scope.get("headers", []):
        if key == b"authorization":
            return hmac.compare_digest(value, f"Bearer {secret}".encode())
    return False


def _snapshot_page(snapshot: Path, after: int) -> bytes:
    rows = []
    if snapshot.exists():
        conn = sqlite3.connect(f"file:{snapshot}?mode=ro&immutable=1", uri=True)
        try:
            rows = conn.execute(
                "SELECT id, source, external_id, content_hash, title, url, author, text, published_at,"
                " fetched_at, raw_json FROM items WHERE id > ? ORDER BY id LIMIT ?", (after, PAGE)).fetchall()
        except sqlite3.OperationalError:  # a snapshot whose collection stored nothing has no table
            rows = []
        finally:
            conn.close()
    return gzip.compress("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode())


def _refresh() -> bytes:
    req = urllib.request.Request(os.environ["ECHOWATCH_DEPLOY_HOOK"], method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        resp.read()
    return b"rebuild requested"


async def _reply(send, status: int, body: bytes, ctype: str = "text/plain; charset=utf-8") -> None:
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", ctype.encode()), (b"cache-control", b"no-store")]})
    await send({"type": "http.response.body", "body": body})


def with_deploy_paths(inner, snapshot: Path):
    """Wrap the demo app with the two deployment paths (see api/index.py)."""

    async def app(scope, receive, send):
        path = scope.get("path", "") if scope["type"] == "http" else ""
        if path == "/_demo/snapshot":
            if not _bearer_ok(scope, os.environ.get("ECHOWATCH_SNAPSHOT_TOKEN", "")):
                await _reply(send, 404, b"not found")
                return
            query = parse_qs(scope.get("query_string", b"").decode())
            after = query.get("after", ["0"])[0]
            body = _snapshot_page(snapshot, int(after) if after.isdigit() else 0)
            await _reply(send, 200, body, "application/gzip")
            return
        if path == "/_demo/refresh":
            if not (_bearer_ok(scope, os.environ.get("CRON_SECRET", ""))
                    and os.environ.get("ECHOWATCH_DEPLOY_HOOK")):
                await _reply(send, 404, b"not found")
                return
            await _reply(send, 200, _refresh())
            return
        await inner(scope, receive, send)

    return app
