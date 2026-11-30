"""Operational CLI and endpoints: serve wiring, backup, version, health routes.

Run with pytest, or directly: python3 tests/test_cli_ops.py
"""

import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.models import Item
from echowatch.store import Store

SRC = str(Path(__file__).resolve().parents[1] / "src")


def _cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "echowatch.cli", *args], capture_output=True, text=True,
                          env={"PYTHONPATH": SRC, "PATH": "/usr/bin:/bin"})


def test_backup_is_consistent_and_refuses_overwrite():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "src.db")
        store = Store(db)
        store.insert(Item("hn", "1", "hello", "https://x/1"))
        store.close()
        dest = str(Path(tmp) / "bk" / "copy.db")
        r = _cli("--db", db, "backup", "--to", dest)
        assert r.returncode == 0 and "integrity=ok" in r.stdout, r.stdout + r.stderr
        assert Store(dest).count() == 1
        assert _cli("--db", db, "backup", "--to", dest).returncode == 2  # exists, no --force
        assert _cli("--db", db, "backup", "--to", dest, "--force").returncode == 0
        assert _cli("--db", str(Path(tmp) / "missing.db"), "backup", "--to", dest + "2").returncode == 2


def test_brief_lands_where_the_dashboard_lists_it():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "b.db")
        store = Store(db)
        store.insert(Item("hn", "1", "Acme ships", "https://x/1"))
        store.close()
        r = _cli("--db", db, "brief", "--keyword", "Acme", "--period", "7d", "--format", "md")
        assert r.returncode == 0, r.stdout + r.stderr
        files = list((Path(tmp) / "briefs").glob("brief-Acme-7d-*.md"))
        assert len(files) == 1 and files[0].read_text(encoding="utf-8").strip()
        assert _cli("--db", db, "brief", "--keyword", "Acme", "--period", "bogus").returncode == 2


def test_version_and_subs_cli():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "v.db")
        r = _cli("--db", db, "version")
        assert r.returncode == 0 and r.stdout.startswith("EchoWatch ") and "caliber" in r.stdout
        assert _cli("--db", db, "subs", "add", "--name", "Acme").returncode == 2  # no terms
        assert _cli("--db", db, "subs", "add", "--name", "Acme", "--any", "acme").returncode == 0
        assert "Acme" in _cli("--db", db, "subs", "list").stdout


def test_settings_cli_for_headless_setup():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "s.db")
        assert _cli("--db", db, "settings", "set", "auto_collect", "1").returncode == 0
        assert _cli("--db", db, "settings", "set", "display_tz", "Asia/Shanghai").returncode == 0
        assert _cli("--db", db, "settings", "set", "display_tz", "Mars/Base").returncode == 2
        assert _cli("--db", db, "settings", "set", "collect_interval_minutes", "1").returncode == 2
        assert _cli("--db", db, "settings", "set", "session_secret", "x").returncode == 2  # not settable
        out = _cli("--db", db, "settings", "list").stdout
        assert "auto_collect=1" in out and "display_tz=Asia/Shanghai" in out
        assert _cli("--db", db, "subs", "add", "--name", "Acme", "--any", "acme").returncode == 0
        dup = _cli("--db", db, "subs", "add", "--name", "Acme", "--any", "acme")
        assert dup.returncode == 2 and "already exists" in dup.stdout


def test_app_exposes_health_and_version_routes():
    try:
        from echowatch.web.app import create_app
    except ImportError:  # pragma: no cover
        return
    try:
        app = create_app(":memory:")
    except RuntimeError:  # pragma: no cover - web group not installed
        print("skip: web group not installed")
        return
    paths = {getattr(r, "path", "") for r in app.routes}
    for p in ("/healthz", "/version", "/api/receipt", "/mentions.csv", "/triage", "/alerts/check"):
        assert p in paths, p
    health = next(r for r in app.routes if getattr(r, "path", "") == "/healthz").endpoint()
    assert health["status"] == "ok"


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_cli_ops: {len(tests)}/{len(tests)} PASS")
