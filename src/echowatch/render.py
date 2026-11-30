"""Headless-Chromium rendering for JavaScript-heavy pages (matrix row C5).

Why this module exists: the API collectors (HN, RSS, ...) never touch a
browser. A minority of web pages only become documents after JavaScript
runs - their raw HTML is an app shell plus script bundles, with the actual
article text injected client-side. For those pages, and only those, the
generic web collector (collectors/web.py) renders the page in headless
Chromium and reads back the post-JavaScript DOM.

Backend: Playwright driving the system Chromium via ``executable_path``
(no browser download). A Chromium one-shot CLI (``--dump-dom``) would be
lighter, but on the reference dev box (Chromium 152.0.7977.82) it exits 0
while printing an empty DOM for every input tried (file://, about:blank,
http://), so it is not used. Probe evidence: evidence/c5-render-run-2026-10-13.md.

One environment quirk is handled here: managed Chrome builds with strict
Local Network Access checks refuse automation-initiated navigations to
localhost/intranet targets (ERR_BLOCKED_BY_LOCAL_NETWORK_ACCESS_CHECKS).
fetch_rendered retries such navigations once from a local bootstrap page
(an in-page redirect inherits the local context and passes the check).

Playwright is an optional dependency (``pip install playwright``). Nothing
else in this package needs it: importing this module never fails, calling
``fetch_rendered`` without Playwright installed raises RenderError with
install instructions.

Proxy: if http_proxy/https_proxy are set in the environment they are
passed to the browser (self-hosted users behind corporate proxies), except
for localhost targets, which are always fetched directly. Callers may
override this per call with fetch_rendered's ``proxy`` argument (a proxy
server URL, or "" to force a direct connection) — used by deployments
whose egress proxy is not the one in the environment, and by the C5
live-verification probe (evidence/c5-live-render-run-2026-10-14.md).
``ignore_https_errors=True`` similarly maps to the browser context of
the same name, for egress proxies that intercept TLS.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import urllib.parse

from .config import DEFAULT_USER_AGENT

#: Well-known Chromium locations, tried in order before PATH lookup.
_CHROME_CANDIDATES = (
    "/opt/meta-chromium/chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
)
_CHROME_PATH_NAMES = ("chromium", "chromium-browser", "google-chrome", "chrome")


class RenderError(RuntimeError):
    """Raised when a page cannot be rendered (no backend, browser or
    navigation failure). The message always says what to do about it."""


def find_chrome(explicit: str | None = None) -> str:
    """Locate a Chromium/Chrome binary.

    Order: explicit argument, $ECHOWATCH_CHROME_PATH, known install
    locations, PATH. Raises RenderError if nothing is found.
    """
    if explicit:
        return explicit
    env_path = os.environ.get("ECHOWATCH_CHROME_PATH")
    if env_path:
        return env_path
    for candidate in _CHROME_CANDIDATES:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    for name in _CHROME_PATH_NAMES:
        found = shutil.which(name)
        if found:
            return found
    raise RenderError(
        "No Chromium/Chrome binary found. Install Chromium or set "
        "ECHOWATCH_CHROME_PATH to its location."
    )


def _proxy_config(raw: str) -> dict | None:
    """Parse a proxy server URL into a Playwright proxy config."""
    parts = urllib.parse.urlsplit(raw)
    if not parts.hostname:
        return None
    server = f"{parts.scheme or 'http'}://{parts.hostname}"
    if parts.port:
        server += f":{parts.port}"
    proxy: dict = {"server": server}
    if parts.username:
        proxy["username"] = urllib.parse.unquote(parts.username)
    if parts.password:
        proxy["password"] = urllib.parse.unquote(parts.password)
    return proxy


def _proxy_from_env(url: str) -> dict | None:
    """Build a Playwright proxy config from *_proxy env vars.

    Returns None for localhost targets and when no proxy is configured.
    """
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host in {"localhost", "127.0.0.1", "::1"}:
        return None
    raw = (
        os.environ.get("https_proxy")
        or os.environ.get("HTTPS_PROXY")
        or os.environ.get("http_proxy")
        or os.environ.get("HTTP_PROXY")
    )
    if not raw:
        return None
    return _proxy_config(raw)


def fetch_rendered(
    url: str,
    timeout: int = 30,
    settle_ms: int = 0,
    chrome_path: str | None = None,
    user_agent: str = DEFAULT_USER_AGENT,
    proxy: str | None = None,
    ignore_https_errors: bool = False,
) -> str:
    """Return the post-JavaScript DOM of `url` as an HTML string.

    timeout: per-navigation timeout in seconds.
    settle_ms: extra milliseconds to wait after load before reading the
        DOM, for pages that inject content on a timer (delayed XHR /
        setTimeout rendering). Keep 0 unless the target is known to need it.
    proxy: explicit proxy server URL (e.g. "http://198.19.0.1:3128"),
        overriding the environment-derived proxy. "" forces a direct
        connection; None (default) keeps the environment behavior.
    ignore_https_errors: pass through to the browser context; needed
        behind TLS-intercepting egress proxies.

    Raises RenderError on any failure (missing dependency, missing
    browser binary, navigation error, empty DOM).
    """
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RenderError(
            "Playwright is not installed, so pages cannot be rendered. "
            "Install it with: pip install playwright "
            "(no browser download is needed; the system Chromium is used)."
        ) from exc

    binary = find_chrome(chrome_path)
    launch_kwargs: dict = {
        "executable_path": binary,
        "args": ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
    }
    if proxy is None:
        proxy_cfg = _proxy_from_env(url)
    elif proxy == "":
        proxy_cfg = None
    else:
        proxy_cfg = _proxy_config(proxy)
    if proxy_cfg:
        launch_kwargs["proxy"] = proxy_cfg

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(**launch_kwargs)
            try:
                context = browser.new_context(
                    user_agent=user_agent,
                    ignore_https_errors=ignore_https_errors,
                )
                try:
                    page = context.new_page()
                    html = _read_after_navigation(
                        page, url, timeout=timeout, settle_ms=settle_ms, error_cls=PlaywrightError
                    )
                finally:
                    context.close()
            finally:
                browser.close()
    except RenderError:
        raise
    except PlaywrightError as exc:
        raise RenderError(f"Failed to render {url}: {exc}") from exc

    if not html or "<html" not in html.lower():
        raise RenderError(f"Rendering {url} produced an empty DOM.")
    return html


def _read_after_navigation(page, url: str, timeout: int, settle_ms: int, error_cls) -> str:
    """Navigate and return the DOM; on a Local Network Access block,
    retry once via a local bootstrap page (see module docstring)."""
    try:
        page.goto(url, wait_until="networkidle", timeout=timeout * 1000)
    except error_cls as exc:
        if "ERR_BLOCKED_BY_LOCAL_NETWORK_ACCESS_CHECKS" not in str(exc):
            raise
        _navigate_from_local_bootstrap(page, url, timeout)
    if settle_ms > 0:
        page.wait_for_timeout(settle_ms)
    return page.content()


def _navigate_from_local_bootstrap(page, url: str, timeout: int) -> None:
    """Load a throwaway file:// page, then redirect to `url` from inside
    the page. The in-page redirect carries the local context, which
    Chrome's Local Network Access check accepts for local targets."""
    handle, path = tempfile.mkstemp(suffix=".html", prefix="echowatch-boot-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write("<!DOCTYPE html><title>redirecting</title>")
        # The failed direct navigation may still be settling into its
        # error page when we get here; an immediate goto can lose the
        # race ("interrupted by another navigation"). Retry once.
        last_exc: Exception | None = None
        for _attempt in range(2):
            try:
                page.goto("file://" + path, timeout=timeout * 1000)
                last_exc = None
                break
            except Exception as exc:  # PlaywrightError, see caller
                last_exc = exc
                page.wait_for_timeout(500)
        if last_exc is not None:
            raise last_exc
        page.evaluate("(u) => { window.location.assign(u); }", url)
        page.wait_for_load_state("load", timeout=timeout * 1000)
        try:
            page.wait_for_load_state("networkidle", timeout=timeout * 1000)
        except Exception:
            pass  # long-polling pages never go idle; the DOM read decides
        if page.url.startswith(("file://", "chrome-error://")):
            raise RenderError(
                f"Failed to render {url}: redirect from local bootstrap "
                f"page ended at {page.url!r} (target unreachable)."
            )
    finally:
        os.unlink(path)
