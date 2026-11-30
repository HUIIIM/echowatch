## What

<!-- One paragraph: what changes and why. Link the issue: Closes #… -->

## How verified

- [ ] `make check` passes (ruff + tests)
- [ ] New behavior has tests that assert real computed values
- [ ] UI changes: checked zh and en, light and dark, 390px width (screenshots below)

## Checklist

- [ ] No invented numbers — unknown stays "—", estimates are labeled
- [ ] Thresholds/formulas changed? `CALIBER_VERSION` bumped and `docs/concepts.md` updated
- [ ] Docs updated (`docs/`, README) and `CHANGELOG.md` → *Unreleased*
- [ ] New UI strings have zh and en (`web/i18n.py`)
