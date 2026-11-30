"""Layout gate for the demo: run before every deploy (static export) and after (live sandbox).

Opens the main pages in both languages at phone and desktop width in a real
browser and fails on what visitors would see as broken layout:

    - horizontal scroll (page wider than the screen)
    - a header taller than it should be (something pushed into it)
    - a read-only note placed outside the page body
    - main navigation cut off on tablet and desktop (phones scroll it by design)
    - page script errors
    - any page that does not load with HTTP 200 (an error page has no layout to break)

Saves one screenshot per page and width to --shots for a final look by eye.

    python3 deploy/static/check_layout.py --site /tmp/echowatch-site --shots /tmp/shots
    python3 deploy/static/check_layout.py --url https://demo.vertciti.com --shots /tmp/shots

Needs the Python Playwright package and a Chromium it can launch; point
--chrome (or ECHOWATCH_CHROME_PATH) at one when Playwright's own is missing.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import os
import sys
import threading
from pathlib import Path

PAGES = ["/", "/mentions/", "/events/", "/compare/", "/alerts/", "/subscriptions/", "/briefs/",
         "/settings/", "/sources/", "/api/docs/"]
WIDTHS = {"phone": (390, 844), "tablet": (1024, 768), "desktop": (1280, 900), "wide": (1440, 900)}
MAX_HEADER = {"phone": 260, "tablet": 200, "desktop": 200, "wide": 200}  # px; the normal header is well under both


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass


def serve(site: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(_Quiet, directory=str(site))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def english(base: str, page, path: str) -> str:
    """The exported English twin of a page: follow the page's own language link."""
    page.goto(base + path)
    href = page.evaluate("""() => { const a = [...document.querySelectorAll('a')]
        .find(a => /^(English|EN)$/i.test(a.textContent.trim())); return a ? a.getAttribute('href') : null }""")
    return base + href if href and href.startswith("/") else ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--site", help="folder written by export.py")
    src.add_argument("--url", help="a running dashboard, e.g. the sandbox")
    ap.add_argument("--shots", required=True)
    ap.add_argument("--chrome", default=os.environ.get("ECHOWATCH_CHROME_PATH", ""),
                    help="Chromium/headless-shell binary (default: Playwright's own)")
    args = ap.parse_args()

    from playwright.sync_api import sync_playwright

    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)
    if args.url:
        httpd, base, site = None, args.url.rstrip("/"), None
    else:
        site = Path(args.site)
        httpd, base = serve(site)
    problems: list[str] = []
    checked = 0
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=args.chrome or None)
            for name, (w, h) in WIDTHS.items():
                page = browser.new_page(viewport={"width": w, "height": h})
                errors: list[str] = []
                page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
                urls = []
                for path in PAGES:
                    if site is None:  # live server: plain routes, English by query
                        live = path.rstrip("/") or "/"
                        urls += [("zh", path, base + live), ("en", path, base + live + "?lang=en")]
                    elif (site / path.lstrip("/") / "index.html").exists():
                        urls.append(("zh", path, base + path))
                        en = english(base, page, path)
                        if en:
                            urls.append(("en", path, en))
                for lang, path, url in urls:
                    errors.clear()
                    resp = page.goto(url, wait_until="load")
                    m = page.evaluate("""() => ({
                        sw: document.documentElement.scrollWidth, vw: innerWidth,
                        header: (document.querySelector('header') || {}).offsetHeight || 0,
                        stray: document.querySelectorAll('header .static-lock, nav .static-lock').length,
                        navcut: (n => n ? n.scrollWidth - n.clientWidth : 0)(document.querySelector('.mainnav')) })""")
                    label = f"{lang} {name} {path}"
                    if resp is None or resp.status != 200:
                        problems.append(f"{label}: HTTP {resp.status if resp else 'no response'}")
                    if m["sw"] > m["vw"] + 1:
                        problems.append(f"{label}: page is {m['sw']}px wide on a {m['vw']}px screen")
                    if m["header"] > MAX_HEADER[name]:
                        problems.append(f"{label}: header is {m['header']}px tall (max {MAX_HEADER[name]})")
                    if name != "phone" and m["navcut"] > 1:
                        problems.append(f"{label}: navigation cut off by {m['navcut']}px")
                    if m["stray"]:
                        problems.append(f"{label}: read-only note inside the header/nav")
                    if errors:
                        problems.append(f"{label}: script error {errors[0]}")
                    slug = (path.strip("/") or "home").replace("/", "-")
                    page.screenshot(path=str(shots / f"{lang}-{name}-{slug}.png"))
                    checked += 1
            browser.close()
    finally:
        if httpd:
            httpd.shutdown()
    for p in problems:
        print("FAIL", p)
    print(f"layout: {checked} page views checked, {len(problems)} problem(s); screenshots in {shots}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
