"""C5 live-render probe (2026-10-14): can Chromium on this box navigate
DIRECTLY to a public URL, by any transport?

Round 1 (via fetch_rendered's new proxy / ignore_https_errors params):
  A proxy=http://198.19.0.1:3128 + ignore_https_errors, https URL
  B proxy="" (env still leaks in - see round 2 V1) + ignore_https_errors
  C env-derived egress proxy (with credentials) + ignore_https_errors
  D proxy=198.19.0.1:3128 + ignore_https_errors, http URL
Round 2 (raw Playwright):
  V1 *_proxy env scrubbed in-process, no proxy anywhere (true direct)
  V2 --proxy-server=http://198.19.0.1:3128 launch argument
  V3 per-context proxy (new_context(proxy=...))
  V4 browser-level proxy, different target (example.com)

Result on 2026-10-14: every attempt failed - ERR_TUNNEL_CONNECTION_FAILED
for all proxied navigations, ERR_SSL_PROTOCOL_ERROR for true direct,
ERR_EMPTY_RESPONSE for plain HTTP via the proxy - while curl/urllib
through the same proxies fetched the same page fine (HTTP 200,
5,808 bytes). See evidence/c5-live-render-run-2026-10-14.md.

Run:  ~/workspace/.qa-venv/bin/python evidence/c5_live_render_probe.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from listen_mvp.extract import extract_article
from listen_mvp.render import RenderError, fetch_rendered

URL = "https://quotes.toscrape.com/js/"
HTTP_URL = "http://quotes.toscrape.com/js/"
PROXY = "http://198.19.0.1:3128"

ATTEMPTS = [
    ("A proxy=198 + ignore_https_errors, https",
     dict(url=URL, proxy=PROXY, ignore_https_errors=True)),
    ("B proxy='' + ignore_https_errors, https",
     dict(url=URL, proxy="", ignore_https_errors=True)),
    ("C env-derived proxy + ignore_https_errors, https",
     dict(url=URL, proxy=None, ignore_https_errors=True)),
    ("D proxy=198 + ignore_https_errors, http",
     dict(url=HTTP_URL, proxy=PROXY, ignore_https_errors=True)),
]


def round1() -> bool:
    for label, kwargs in ATTEMPTS:
        print(f"\n=== {label} ===", flush=True)
        try:
            html = fetch_rendered(timeout=25, settle_ms=1500, **kwargs)
        except RenderError as exc:
            print(f"FAIL RenderError: {str(exc).replace(chr(10), ' ')[:300]}", flush=True)
            continue
        title, text = extract_article(html)
        print(f"SUCCESS chars={len(html)} title={title!r} "
              f"text_chars={len(text)} quote_blocks={html.count(chr(34)) and html.count('class=' + chr(34) + 'quote' + chr(34))}")
        return True
    return False


def round2() -> bool:
    for var in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
                "all_proxy", "ALL_PROXY"):
        os.environ.pop(var, None)
    from listen_mvp.render import find_chrome
    from playwright.sync_api import sync_playwright

    binary = find_chrome()
    args = ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"]

    def nav(label, page, url) -> bool:
        try:
            page.goto(url, wait_until="networkidle", timeout=25000)
            html = page.content()
            print(f"{label}: SUCCESS chars={len(html)}")
            return True
        except Exception as exc:  # noqa: BLE001
            print(f"{label}: FAIL {str(exc).replace(chr(10), ' ')[:180]}")
            return False

    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=binary, args=args)
        ok = nav("V1 direct-scrubbed", b.new_context(ignore_https_errors=True).new_page(), URL)
        b.close()
        if ok:
            return True
        b = pw.chromium.launch(executable_path=binary, args=args + [f"--proxy-server={PROXY}"])
        ok = nav("V2 proxy-server-arg", b.new_context(ignore_https_errors=True).new_page(), URL)
        b.close()
        if ok:
            return True
        b = pw.chromium.launch(executable_path=binary, args=args)
        ctx = b.new_context(ignore_https_errors=True, proxy={"server": PROXY})
        ok = nav("V3 context-proxy", ctx.new_page(), URL)
        b.close()
        if ok:
            return True
        b = pw.chromium.launch(executable_path=binary, args=args, proxy={"server": PROXY})
        nav("V4 browser-proxy example.com", b.new_context(ignore_https_errors=True).new_page(),
            "https://example.com/")
        b.close()
    return False


if __name__ == "__main__":
    done = round1() or round2()
    print("\nRESULT:", "DIRECT NAVIGATION WORKS" if done else "ALL ATTEMPTS FAILED")
    raise SystemExit(0 if done else 1)
