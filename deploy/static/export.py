"""Export the public demo as a static site (any static host: Netlify, Pages, S3).

The demo is read-only, so every page it can show is a pure function of the
snapshot database. This script drives the real app in-process (demo mode:
pseudonymized authors, no writes), crawls every same-site page reachable from
the navigation - filter tabs, windows, paging, both languages - saves each
one as a file and rewrites links to those files. Forms cannot run on a static
host, so an injected script explains that search, filters and changes need a
self-hosted install instead of failing silently.

    python3 deploy/static/export.py --db deploy/vercel/demo.db --out /tmp/site

Writes netlify.toml and _headers next to the pages.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import os
import re
import shutil
import sys
from collections import deque
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ["ECHOWATCH_DEMO"] = "1"
os.environ.setdefault("ECHOWATCH_TZ", "Asia/Shanghai")

SKIP_PREFIXES = ("/backup.db", "/login", "/logout", "/api/overview", "/api/mentions", "/api/events",
                 "/api/briefs", "/api/settings", "/static/")
KEEP_API = ("/api/docs", "/api/v1/openapi.json", "/api/receipt")
#: Links that only work on a live server: kept visible, explained on click.
LIVE_ONLY = ("/backup.db",)
HREF = re.compile(r'(href|action)="([^"]*)"')
STATIC_NOTE = {
    "zh": "静态演示：搜索、筛选和所有修改需要自托管版本。",
    "en": "Static demo: search, filters and changes need a self-hosted install.",
}
GUARD = """<style>
.static-lock{border-left:4px solid var(--yellow,#FFCE00);background:var(--soft,#F5F5F5);padding:10px 14px;margin:0 0 12px;
  font-size:14px;line-height:1.6;color:var(--fg,#000)}
.static-lock a{font-weight:800}
form.static-off input,form.static-off select,form.static-off textarea,form.static-off button{opacity:1 !important;cursor:not-allowed;
  background:var(--soft,#F3F3F3) !important;border:2px dashed var(--fg-3,#6B6B6B) !important;
  color:var(--fg-2,#3F3F3F) !important;-webkit-text-fill-color:var(--fg-2,#3F3F3F) !important}
form.static-off ::placeholder{color:var(--fg-2,#3F3F3F);-webkit-text-fill-color:var(--fg-2,#3F3F3F);opacity:1}
</style>
<script>
/* static demo: nothing can be submitted here - say so where people type, not only at the top */
(function(){var zh=(document.documentElement.lang||"").indexOf("zh")===0;
var msg=zh?"%(zh)s":"%(en)s";
var lock=zh?"演示站只读：这里的输入不会保存，也不会执行。想完整试用（新建订阅、处置提及、设置预警），请自托管或申请试用。"
           :"Read-only demo: nothing typed here is saved or run. To try everything (subscriptions, triage, alerts), self-host or request a trial.";
var link="https://github.com/HUIIIM/echowatch#quick-start";
function note(){var b=document.querySelector(".demo-bar .wrap");if(!b){alert(msg);return}
var n=document.getElementById("static-note");if(!n){n=document.createElement("b");n.id="static-note";b.appendChild(n)}
n.textContent=" "+msg}
function off(f){if(f.classList.contains("static-off"))return;f.classList.add("static-off");
f.querySelectorAll("input,select,textarea,button").forEach(function(el){el.disabled=true;
/* a disabled empty date box renders blank on iOS: show the message instead */
if(el.type==="date"&&!el.value){el.type="text";el.placeholder="x"}
if(el.placeholder)el.placeholder=zh?"演示站不可输入":"Not available on the demo"});
/* the note goes above real input forms in the page body only - never the header search or one-button forms */
var fields=f.querySelectorAll("input:not([type=hidden]),select,textarea").length;
var big=(f.method||"").toLowerCase()==="post"&&!f.closest("header")&&(fields>1||f.classList.contains("form"));
if(big){var d=document.createElement("p");d.className="static-lock";d.setAttribute("role","note");
d.innerHTML=lock+' <a href="'+link+'">'+(zh?"如何自托管 →":"How to self-host →")+"</a>";f.parentNode.insertBefore(d,f)}}
function lockAll(){document.querySelectorAll("form").forEach(off)}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",lockAll);else lockAll();
document.addEventListener("submit",function(e){e.preventDefault();note()},true);
document.addEventListener("click",function(e){var a=e.target.closest&&e.target.closest('a[href="#live-only"]');if(a){e.preventDefault();note()}},true);
HTMLFormElement.prototype.submit=function(){note()};})();
</script>"""


def norm(url: str) -> str | None:
    """Canonical same-site GET URL to export, or None to leave the link alone."""
    url = html.unescape(url).split("#")[0]
    if not url.startswith("/") or url.startswith("//"):
        return None
    parts = urlsplit(url)
    if parts.path.startswith(SKIP_PREFIXES):
        return None
    if parts.path.startswith("/api/") and not parts.path.startswith(KEEP_API):
        return None
    query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False) if k not in ("msg", "reveal"))
    return parts.path + ("?" + urlencode(query) if query else "")


def target(url: str) -> str:
    """Published path for a canonical URL."""
    path, _, query = url.partition("?")
    if path.endswith((".json", ".md", ".html", ".csv")) and not query:
        return path
    if path == "/api/receipt":
        return f"/_json/{hashlib.sha1(url.encode()).hexdigest()[:12]}.json"
    if path == "/mentions.csv":
        return f"/_csv/{hashlib.sha1(url.encode()).hexdigest()[:12]}.csv"
    if query:
        return f"/_v/{hashlib.sha1(url.encode()).hexdigest()[:12]}/"
    return path.rstrip("/") + "/" if path != "/" else "/"


def file_for(published: str, out: Path) -> Path:
    rel = published.lstrip("/")
    return out / (rel + "index.html" if published.endswith("/") else rel)


class InProcess:
    """Minimal ASGI client (no network, no extra dependencies)."""

    def __init__(self, app) -> None:
        self.app, self.n = app, 0

    def get(self, url: str) -> tuple[int, dict, bytes]:
        self.n += 1
        path, _, query = url.partition("?")
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
                 "scheme": "https", "path": path, "raw_path": path.encode(), "query_string": query.encode(),
                 "root_path": "", "server": ("demo", 443),
                 # a fresh client address per request keeps the demo rate limiter out of the crawl
                 "client": (f"10.{self.n // 65536 % 256}.{self.n // 256 % 256}.{self.n % 256}", 1),
                 "headers": [(b"host", b"demo")]}
        sent = {"status": 0, "headers": {}, "body": b""}

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            if message["type"] == "http.response.start":
                sent["status"] = message["status"]
                sent["headers"] = {k.decode(): v.decode() for k, v in message.get("headers", [])}
            elif message["type"] == "http.response.body":
                sent["body"] += message.get("body", b"")

        asyncio.run(self.app(scope, receive, send))
        return sent["status"], sent["headers"], sent["body"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=str(ROOT / "deploy" / "vercel" / "demo.db"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-pages", type=int, default=1500)
    ap.add_argument("--max-per-path", type=int, default=250, help="query variants kept per page path")
    args = ap.parse_args()

    from echowatch.web.app import STATIC_DIR, create_app

    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    work = Path(args.out + ".work")
    work.mkdir(exist_ok=True)
    db = work / "demo.db"
    shutil.copyfile(args.db, db)
    client = InProcess(create_app(str(db), config_dir=str(ROOT / "configs")))

    seen: set[str] = set()
    per_path: dict[str, int] = {}
    queue = deque(["/", "/?lang=en", "/api/docs", "/api/v1/openapi.json"])
    pages, skipped = [], 0
    while queue and len(pages) < args.max_pages:
        url = norm(queue.popleft())
        if url is None or url in seen:
            continue
        seen.add(url)
        path = url.split("?")[0]
        if per_path.get(path, 0) >= args.max_per_path:
            skipped += 1
            continue
        per_path[path] = per_path.get(path, 0) + 1
        status, headers, body = client.get(url)
        if status != 200:
            continue
        pages.append((url, headers.get("content-type", ""), body))
        if "text/html" in headers.get("content-type", ""):
            for _, link in HREF.findall(body.decode("utf-8", "replace")):
                n = norm(link)
                if n is not None and n not in seen:
                    queue.append(n)

    exported = {url for url, _, _ in pages}

    def rewrite(match: re.Match) -> str:
        attr, link = match.groups()
        if html.unescape(link).split("?")[0] in LIVE_ONLY:
            return f'{attr}="#live-only"'
        n = norm(link)
        if n is None or n not in exported:
            return match.group(0)
        frag = "#" + link.split("#", 1)[1] if "#" in link else ""
        return f'{attr}="{html.escape(target(n))}{frag}"'

    for url, ctype, body in pages:
        dest = file_for(target(url), out)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if "text/html" in ctype:
            text = HREF.sub(rewrite, body.decode("utf-8"))
            text = text.replace("</body>", GUARD % STATIC_NOTE + "</body>", 1)
            dest.write_text(text, encoding="utf-8")
        else:
            dest.write_bytes(body)

    shutil.copytree(STATIC_DIR, out / "static")
    (out / "404.html").write_text(
        '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=/">'
        '<title>EchoWatch demo</title><a href="/">EchoWatch demo</a>', encoding="utf-8")
    (out / "_headers").write_text(
        "/*\n  X-Content-Type-Options: nosniff\n  X-Frame-Options: DENY\n  Referrer-Policy: same-origin\n"
        "  X-Robots-Tag: noindex\n/static/*\n  Cache-Control: public, max-age=86400\n", encoding="utf-8")
    (out / "netlify.toml").write_text('[build]\n  publish = "."\n  command = ""\n', encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"exported {len(pages)} pages ({skipped} extra query variants skipped), {size / 1e6:.1f} MB -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
