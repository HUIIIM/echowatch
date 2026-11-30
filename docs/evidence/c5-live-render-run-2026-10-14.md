# C5 live-render re-verification — 2026-10-14

Goal of this round: retire the 2026-10-13 caveat. Last round's proof
rendered the live page's exact bytes from a local mirror because
Chromium in this sandbox had no public egress. This round tries to
navigate Chromium **directly** to https://quotes.toscrape.com/js/,
using the egress proxy http://198.19.0.1:3128 (which curl/urllib use
successfully) plus `ignore_https_errors`.

**Verdict: still restricted on this box.** Every Chromium transport
failed, with the same failure shapes as 2026-10-13. The 2026-10-13
evidence (mirror-render through the unmodified code path) therefore
stands unchanged as the C5 store proof. Nothing below is dressed up:
the direct-navigation goal was NOT met here.

## Code change that this round added (capability, not a workaround)

`listen_mvp/render.py` — `fetch_rendered()` gains two keyword args:
- `proxy: str | None = None` — explicit proxy server URL overriding
  the environment-derived proxy; `""` forces a direct connection;
  None keeps the previous env behavior. Parsed by the same helper the
  env path uses (credentials in the URL are split out properly).
- `ignore_https_errors: bool = False` — passed to the browser context
  (the page is now created from `browser.new_context(...)`).

On an unrestricted host these are exactly the knobs a self-hoster
behind a corporate/TLS-intercepting proxy needs; here they were the
instruments of the attempts below. Existing behavior is unchanged by
default, and tests/test_render.py still passes (QA venv, 1/1).

## Same-session baselines (the network itself works)

| client | target | result |
|---|---|---|
| curl via http://198.19.0.1:3128 | https://quotes.toscrape.com/js/ | **200, 5,808 bytes** |
| curl via env egress proxy | https://quotes.toscrape.com/js/ | **200, 5,808 bytes** |
| urllib via http://198.19.0.1:3128 | https://quotes.toscrape.com/js/ | **200, 5,808 bytes** |

So the proxies carry the page fine for non-Chromium clients — the
block is specific to Chromium's own egress from this sandbox.

## Attempts (probe: evidence/c5_live_render_probe.py, QA venv)

Via fetch_rendered with the new parameters:
- A. proxy=http://198.19.0.1:3128, ignore_https_errors=True, HTTPS →
  **ERR_TUNNEL_CONNECTION_FAILED**
- B. proxy="" + ignore_https_errors=True, HTTPS →
  ERR_TUNNEL_CONNECTION_FAILED (note: Chromium still inherits the
  *_proxy env vars on Linux when no proxy is configured, so this was
  not a true direct attempt; V1 below is)
- C. env-derived egress proxy (with credentials), ignore_https_errors
  =True, HTTPS → **ERR_TUNNEL_CONNECTION_FAILED**
- D. proxy=http://198.19.0.1:3128, ignore_https_errors=True, HTTP URL →
  **ERR_EMPTY_RESPONSE**

Raw Playwright variants (transports fetch_rendered does not expose):
- V1. *_proxy env scrubbed in-process, no proxy anywhere (true
  direct) → **ERR_SSL_PROTOCOL_ERROR** (TLS interception at the
  sandbox boundary; not a certificate error, so ignore_https_errors
  cannot help)
- V2. `--proxy-server=http://198.19.0.1:3128` launch argument →
  ERR_TUNNEL_CONNECTION_FAILED
- V3. per-context proxy (new_context(proxy=...)) →
  ERR_TUNNEL_CONNECTION_FAILED
- V4. browser-level proxy → https://example.com/ →
  ERR_TUNNEL_CONNECTION_FAILED (not target-specific)

## Conclusion

Chromium public egress from this sandbox remains unavailable by every
transport probed (direct / two proxies × three configuration styles /
plain HTTP). This matches the 2026-10-13 finding exactly, so:
- C5's landed status continues to rest on the 2026-10-13 proof
  (live bytes, SHA-256 recorded, rendered through the unmodified
  WebCollector/render/extract code path, stored idempotently).
- The new `proxy` / `ignore_https_errors` parameters are real product
  capability for normal hosts and are how the next attempt should be
  run wherever Chromium egress exists (e.g. CI or a user machine):
  `fetch_rendered(url, proxy="http://198.19.0.1:3128",
  ignore_https_errors=True)` or a WebCollector run with the proxy in
  the environment.
- No claim of direct navigation is made anywhere in the matrix or
  README on the basis of this box.
