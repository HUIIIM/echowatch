"""Project-wide configuration.

The project name lives in exactly one place (APP_NAME) so any future
rename stays a one-line change.

Database location, in priority order:
  1. ECHOWATCH_DB_PATH (environment)
  2. data/listen.db when it already exists - the pre-0.2 default; kept so
     an upgrade never silently starts an empty store next to real data
  3. data/echowatch.db
Paths are relative to the working directory, as before.
"""

import os

from . import __version__

APP_NAME = "EchoWatch"  # Final name, confirmed 2026-10-13 (naming check: docs/research/naming-check-2026-10-13.md).

LEGACY_DB_PATH = "data/listen.db"
DEFAULT_DB_PATH = (
    os.environ.get("ECHOWATCH_DB_PATH")
    or (LEGACY_DB_PATH if os.path.exists(LEGACY_DB_PATH) else "data/echowatch.db")
)
DEFAULT_USER_AGENT = f"EchoWatch/{__version__} (+https://github.com/HUIIIM/echowatch; self-hosted monitoring)"
