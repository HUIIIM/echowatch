#!/usr/bin/env bash
# Contrast gate for the static demo: run after export.py, before every deploy (CI runs it on every PR).
# Every visible text - buttons, disabled form controls, placeholders - must reach WCAG AA against the colour
# actually painted, in both languages, light and dark, phone and desktop.
#   deploy/static/check_contrast.sh /tmp/echowatch-site     (needs node + the playwright package on NODE_PATH)
set -uo pipefail
SITE=${1:?usage: check_contrast.sh <exported-site-dir>}
HERE=$(cd "$(dirname "$0")" && pwd)
PORT=${PORT:-8765}
python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$SITE" >/dev/null 2>&1 &
SERVER=$!
trap 'kill $SERVER' EXIT
sleep 1
BASE="http://127.0.0.1:$PORT"
PAGES="/ /mentions/ /events/ /compare/ /alerts/ /subscriptions/ /briefs/ /settings/ /sources/"
# English twins live under hashed paths; follow each page's own language link
EN=$(cd "$SITE" && for p in $PAGES; do grep -o 'href="/_v/[0-9a-f]*/"[^>]*>\(English\|EN\)<' ".${p}index.html" | head -1 | cut -d'"' -f2; done)
fails=0
for p in $PAGES $EN; do for scheme in light dark; do for width in 390 1280; do
  node "$HERE/contrast_audit.js" "$BASE$p" --scheme $scheme --width $width || fails=$((fails + 1))
done; done; done
echo "contrast gate: $fails failing run(s)"
exit $((fails > 0))
