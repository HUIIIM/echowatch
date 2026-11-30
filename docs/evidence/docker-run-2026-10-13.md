# S2 Docker one-command deployment - 2026-10-13

## Status: files delivered, NOT run on this host

**This host has no container runtime**: `docker: command not found`,
and `podman` is also absent (checked 2026-10-13). The image was
therefore **not built and not run** here. Nothing below claims a
successful container run.

## Files delivered

| file | contents |
|---|---|
| `Dockerfile` | `python:3.12-slim`, installs the package with the `web` + `mcp` optional groups, `/app/data` volume for the SQLite file, default command serves the dashboard on `0.0.0.0:8321` |
| `docker-compose.yml` | `echowatch` service (dashboard, host port 8321, `./data` mounted over `/app/data`, restart unless-stopped) + `cli` profile service for one-off CLI runs (`docker compose run --rm cli stats`) |
| `.dockerignore` | excludes `.git`, `.venv`, `__pycache__`, `data`, `evidence`, `docs` from the build context |

## What WAS verified

- `docker-compose.yml` parses as valid YAML (PyYAML safe_load):
  services `cli`, `echowatch`; ports `8321:8321`; volume
  `./data:/app/data`; cli entrypoint `python -m listen_mvp.cli`.
- Every command the image would run was verified natively on this
  host in the sibling evidence runs: the dashboard default command
  (`listen_mvp.web.app.run`) served all five routes with HTTP 200
  (evidence/dashboard-run-2026-10-13.md), and the CLI the `cli`
  service wraps is the same `listen_mvp.cli` used by all collector
  evidence runs.
- The `render` optional group (Playwright) is deliberately not in
  the image - it needs browser binaries (~3x image size); the
  Dockerfile header documents how to add it in a derived image.

## To verify on a Docker host (first run checklist)

1. `docker compose build`
2. `docker compose up -d && curl -s localhost:8321/settings` -
   expect HTTP 200 with the store totals.
3. `docker compose run --rm cli sources` - expect the source list.
