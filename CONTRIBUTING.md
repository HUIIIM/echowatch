# Contributing to EchoWatch

Thanks for helping. This page is the whole process.

## Ground rules

1. **No invented numbers.** Unknown data stays unknown ("—" / `None`), never 0. Estimates are
   labeled as estimates. A PR that makes a number look more certain than it is will be declined.
2. **One caliber.** New views reuse `web/views.py` and the shared filter path; never add a second set
   of thresholds.
3. **Clean-room.** Learn ideas from other products; never copy their code, text or assets.
4. **Tests prove behavior.** Assert real computed values, not just shapes.

## Setup

```bash
git clone https://github.com/HUIIIM/echowatch && cd echowatch
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,web,mcp]"
make check          # ruff + full test suite
```

Optional: `pip install pre-commit && pre-commit install` runs ruff on every commit and the test suite
before every push, the same checks as CI.

`test_render` needs a Chromium binary (`ECHOWATCH_CHROME_PATH`). Every test file also runs on its own:
`python tests/test_x.py`.

## Making a change

1. Open an issue first for anything larger than a bug fix, so we can agree on the approach.
2. Branch from `main`: `feat/…`, `fix/…`, `docs/…`, `chore/…`.
3. Keep PRs focused; update docs and `CHANGELOG.md` (*Unreleased*) in the same PR.
4. Commits follow [Conventional Commits](https://www.conventionalcommits.org/): `feat(web): …`,
   `fix(alerting): …`.
5. CI must be green: lint, tests on Python 3.11–3.13, Docker build, CodeQL.

## Where things go

| Change | Location |
|---|---|
| New source without code | `configs/<name>.toml` (see `configs/README.md`) |
| New code collector | `src/echowatch/collectors/` + register in `cli.py` |
| Dashboard page | builder in `web/pages.py`, template in `web/templates/`, strings in `web/i18n.py` (zh and en) |
| Write action | `web/actions.py` (validate input; redirect back with `msg`) |
| MCP tool | transport-free function + registration in `mcp_server.py`, documented in `docs/mcp.md` |
| Thresholds / formulas | `web/views.py` — bump `CALIBER_VERSION` and update `docs/concepts.md` |

## UI

Follow the vertciti.com design DNA in `web/static/ew.css`: black/white, Nunito Sans, square corners,
orange for attention, yellow for estimated, green for measured. Every new string needs both zh and en
(`tests/test_web_views.py` enforces it).

## Reporting security issues

Do not open a public issue — see [SECURITY.md](SECURITY.md).
