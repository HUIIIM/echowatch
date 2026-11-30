#!/bin/sh
# Vercel build for the demo (vercel.json buildCommand).
#
# 1. Vendor the function's runtime dependencies into deploy/vercel/pydeps.
#    Vercel resolves a Python function's packages from pyproject.toml, where
#    the dashboard's packages are an optional extra ([web]) it never selects,
#    so they are installed here and shipped with the function (includeFiles);
#    api/index.py puts the folder on sys.path. Same interpreter as the
#    function runtime, so compiled wheels match. When requirements-lock.txt
#    exists (pip-compile --generate-hashes) the exact pinned versions are
#    installed with hash checking; requirements.txt's ranges are only the
#    fallback, since with them every rebuild could ship different versions.
# 2. Build the demo snapshot (deploy/vercel/build_snapshot.py).
set -eu
PY=$(command -v python3.12 || command -v python3)
rm -rf deploy/vercel/pydeps
if [ -f requirements-lock.txt ]; then
  "$PY" -m pip install --quiet --disable-pip-version-check --require-hashes --target deploy/vercel/pydeps -r requirements-lock.txt
else
  "$PY" -m pip install --quiet --disable-pip-version-check --target deploy/vercel/pydeps -r requirements.txt
fi
"$PY" deploy/vercel/build_snapshot.py
