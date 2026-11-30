#!/bin/sh
# Public demo entrypoint (render.yaml, or any container host with ECHOWATCH_DEMO=1).
#
# The demo needs no persistent disk: on every boot it (re)creates its
# subscriptions, switches the built-in scheduler on and starts serving at
# once; the first collection round starts within a minute and fills the
# store from live public sources. Override the watched brands with
# ECHOWATCH_DEMO_SUBS="Name=term, term; Name2=term".
set -eu

SUBS="${ECHOWATCH_DEMO_SUBS:-Claude=Claude, Anthropic; OpenAI=OpenAI, ChatGPT; MCP=Model Context Protocol, MCP server}"

echo "$SUBS" | tr ';' '\n' | while IFS='=' read -r name terms; do
  name=$(echo "$name" | xargs)
  [ -n "$name" ] || continue
  echowatch subs add --name "$name" --any "$terms" || true   # already there after a restart
done

echowatch settings set auto_collect 1
echowatch settings set collect_interval_minutes "${ECHOWATCH_DEMO_INTERVAL:-60}"
echowatch settings set retention_days "${ECHOWATCH_DEMO_RETENTION:-30}"
echowatch settings set display_tz "${ECHOWATCH_TZ:-Asia/Shanghai}"

exec echowatch serve --host 0.0.0.0 --port "${PORT:-8321}"
