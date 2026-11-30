"""Tests for the Chromium rendering layer (echowatch.render).

Needs Playwright + a Chromium binary. When Playwright is not installed in
the interpreter running the tests, the test reports SKIP instead of
failing (rendering is an optional dependency by design).

The page under test is served by a local http.server: its body text only
exists after JavaScript runs, which is exactly the C5 scenario. No
external network is touched.

Run directly (use an interpreter that has playwright):

    python3 tests/test_render.py
"""

import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    import playwright  # noqa: F401

    HAVE_PLAYWRIGHT = True
except ImportError:
    HAVE_PLAYWRIGHT = False

PAGE = """<!DOCTYPE html>
<html><head><title>JS Injection Fixture</title></head>
<body>
  <div id="app">shell only, no article yet</div>
  <script>
    setTimeout(function () {
      var el = document.createElement("article");
      el.innerHTML = "<p>RENDERED-MARKER-7f3a: this paragraph was injected by JavaScript after load.</p>";
      document.getElementById("app").appendChild(el);
    }, 250);
  </script>
</body></html>
"""


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (stdlib naming)
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # keep test output clean
        pass


def _serve() -> tuple[HTTPServer, str]:
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


def test_render_injects_js_content():
    if not HAVE_PLAYWRIGHT:
        print("test_render: SKIP (playwright not installed in this interpreter)")
        return
    from echowatch.extract import extract_article
    from echowatch.render import fetch_rendered

    server, url = _serve()
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
        # The marker string exists in the raw bytes only as source code
        # inside the <script>; as extracted article text it must be absent
        # until the script has run.
        _, raw_text = extract_article(raw)
        assert "injected by JavaScript" not in raw_text

        rendered = fetch_rendered(url, timeout=20)
        assert "RENDERED-MARKER-7f3a" in rendered, "marker missing from rendered DOM"
        _, rendered_text = extract_article(rendered)
        assert "injected by JavaScript" in rendered_text
    finally:
        server.shutdown()


if __name__ == "__main__":
    test_render_injects_js_content()
    if HAVE_PLAYWRIGHT:
        print("test_render: 1/1 PASS")
