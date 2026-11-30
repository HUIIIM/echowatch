"""Vercel entrypoint for the public demo (see vercel.json).

Serves the snapshot built by deploy/vercel/build_snapshot.py, in one of two modes:

    default               read-only demo (ECHOWATCH_DEMO=1): one shared copy
    ECHOWATCH_SANDBOX=1   hands-on demo: each visitor gets a private copy that
                          they may change; outbound actions stay closed

The bundle is read-only, so copies live under /tmp (SQLite opens the file
read-write for its schema checks). Private installs never use this file:
run `echowatch serve` or Docker.

Two paths belong to the deployment rather than the product (api/_deploy.py;
the underscore keeps Vercel from making it a function of its own). Both
answer 404 unless their secret is set and presented as a bearer token:

    GET /_demo/snapshot?after=ID   the snapshot's mentions after row ID, 2000 per
                                   page, gzipped JSON lines (ECHOWATCH_SNAPSHOT_TOKEN).
                                   The next build reads them back so the demo's
                                   history grows day by day instead of starting
                                   empty (deploy/vercel/build_snapshot.py).
    GET /_demo/refresh             asks the Deploy Hook in ECHOWATCH_DEPLOY_HOOK
                                   for a rebuild (CRON_SECRET; Vercel Cron sends
                                   it, see vercel.json "crons").
"""

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "src"))
# web dependencies vendored at build time (deploy/vercel/build.sh)
sys.path.insert(0, str(ROOT / "deploy" / "vercel" / "pydeps"))

os.environ.setdefault("ECHOWATCH_TZ", "Asia/Shanghai")
SNAPSHOT = ROOT / "deploy" / "vercel" / "demo.db"
CONFIGS = str(ROOT / "configs")

from _deploy import with_deploy_paths  # noqa: E402


def _build_app():
    if os.environ.get("ECHOWATCH_SANDBOX", "").strip().lower() in ("1", "true", "yes", "on"):
        from echowatch.web.sandbox import SandboxDispatcher  # noqa: E402

        return SandboxDispatcher(str(SNAPSHOT), "/tmp/echowatch-sandbox", CONFIGS)

    os.environ.setdefault("ECHOWATCH_DEMO", "1")
    DB = Path("/tmp/echowatch-demo/echowatch.db")
    if not DB.exists():
        DB.parent.mkdir(parents=True, exist_ok=True)
        if SNAPSHOT.exists():
            shutil.copyfile(SNAPSHOT, DB)
        briefs = SNAPSHOT.parent / "briefs"
        if briefs.is_dir():
            shutil.copytree(briefs, DB.parent / "briefs", dirs_exist_ok=True)

    from echowatch.web.app import create_app  # noqa: E402

    return create_app(str(DB), config_dir=CONFIGS)


app = with_deploy_paths(_build_app(), SNAPSHOT)
