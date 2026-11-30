"""Structured logging: one JSON object per line, with a request id.

`echowatch serve` and the CLI call `setup()` once; everything else gets a
logger from `get(name)` and logs with `extra={...}` fields that end up as
top-level keys in the JSON line. The dashboard middleware (web/app.py)
binds a request id (`X-Request-ID` from a proxy, or a fresh one) to a
context variable, so every line logged while that request runs carries it
- the first thing an operator needs when a page or a webhook fails.

    {"ts": "2026-10-26T17:00:00+00:00", "level": "INFO", "logger": "echowatch.web",
     "msg": "request", "request_id": "…", "method": "GET", "path": "/", "status": 200, "ms": 12}

ECHOWATCH_LOG_LEVEL (default INFO) sets the level; ECHOWATCH_LOG_FORMAT=text
switches to plain lines for a terminal.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import sys
import uuid
from datetime import datetime, timezone

REQUEST_ID: contextvars.ContextVar[str] = contextvars.ContextVar("echowatch_request_id", default="")

_STD = {"name", "msg", "args", "levelname", "levelno", "pathname", "filename", "module", "exc_info",
        "exc_text", "stack_info", "lineno", "funcName", "created", "msecs", "relativeCreated", "thread",
        "threadName", "processName", "process", "message", "taskName", "asctime"}


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        rid = REQUEST_ID.get()
        if rid:
            line["request_id"] = rid
        for key, value in record.__dict__.items():
            if key not in _STD and not key.startswith("_"):
                line[key] = value
        if record.exc_info:
            line["exc"] = self.formatException(record.exc_info)[-2000:]
        return json.dumps(line, ensure_ascii=False, default=str)


class _TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        rid = REQUEST_ID.get()
        extra = " ".join(f"{k}={v}" for k, v in record.__dict__.items() if k not in _STD and not k.startswith("_"))
        base = f"{record.levelname} {record.name}: {record.getMessage()}"
        if rid:
            base += f" request_id={rid}"
        if extra:
            base += " " + extra
        if record.exc_info:
            base += "\n" + self.formatException(record.exc_info)
        return base


def setup(level: str | None = None) -> None:
    """Configure the root `echowatch` logger once (idempotent)."""
    root = logging.getLogger("echowatch")
    if getattr(root, "_echowatch_configured", False):
        return
    handler = logging.StreamHandler(sys.stderr)
    fmt = os.environ.get("ECHOWATCH_LOG_FORMAT", "json").lower()
    handler.setFormatter(_TextFormatter() if fmt == "text" else JSONFormatter())
    root.addHandler(handler)
    root.setLevel((level or os.environ.get("ECHOWATCH_LOG_LEVEL", "INFO")).upper())
    root.propagate = False
    root._echowatch_configured = True  # type: ignore[attr-defined]


def get(name: str) -> logging.Logger:
    return logging.getLogger(f"echowatch.{name}")


def new_request_id(given: str = "") -> str:
    """A proxy-supplied id when it looks sane, else a fresh one."""
    given = (given or "").strip()
    if given and len(given) <= 64 and all(c.isalnum() or c in "-_." for c in given):
        return given
    return uuid.uuid4().hex
