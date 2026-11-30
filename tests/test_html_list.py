"""Tests for the html_list full-text upgrade in from_config.

Covers: full_text defaults on and enriches harvested links with
extracted article bodies; a link whose page fails to fetch keeps its
link-only item instead of failing the fetch; full_text = false skips
article fetching entirely; a non-boolean full_text is a ConfigError;
the client-side keyword filter can match on extracted body text.

No network: _http_get is replaced with a fixture dispatcher.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import echowatch.collectors.from_config as fc
from echowatch.collectors.from_config import (
    ConfigCollector,
    ConfigError,
    load_config,
)

LIST_URL = "https://blog.example.com/index"
A1_URL = "https://blog.example.com/a1"
A2_URL = "https://blog.example.com/a2"
BROKEN_URL = "https://blog.example.com/broken"

LIST_HTML = f"""<!DOCTYPE html><html><head><title>Example Blog</title></head>
<body>
<nav><a href="{A1_URL}">First Post</a></nav>
<main>
  <a href="{A2_URL}">Second Post</a>
  <a href="{BROKEN_URL}">Broken Post</a>
  <a href="{A1_URL}">First Post (duplicate link)</a>
  <a href="mailto:hi@example.com">Email us</a>
</main>
</body></html>"""

_P1 = (
    "The harbour at dawn was loud with gulls and diesel and rope. "
    "Marta counted the crates twice, the way her father had taught her, "
    "and wrote the numbers in a notebook already swollen with salt air. "
    "Nothing about the morning suggested the day would be unusual."
)
_P2 = (
    "By noon the wind had turned. The ferry from the island arrived "
    "three hours late, carrying a chess champion, two goats, and a "
    "brass band that had been hired for a wedding on the wrong shore. "
    "Marta fed the goats before she dealt with the musicians."
)
_P3 = (
    "It is a truth universally acknowledged by harbour clerks that a "
    "manifest is only ever wrong in the interesting direction. The "
    "quixotic inspector who arrived that evening agreed, and stamped "
    "every page twice for emphasis before asking about dinner."
)


def _article(title: str, *paras: str) -> bytes:
    body = "".join(f"<p>{p}</p>" for p in paras)
    return (
        f"<!DOCTYPE html><html><head><title>{title}</title></head>"
        f"<body><article><h1>{title}</h1>{body}</article></body></html>"
    ).encode()


PAGES = {
    LIST_URL: LIST_HTML.encode("utf-8"),
    A1_URL: _article("First Post - Site Name", _P1, _P2),
    A2_URL: _article("Second Post - Site Name", _P3, _P1),
}


def fake_http_get_factory(calls: list):
    def fake(url: str, timeout: int) -> bytes:
        calls.append(url)
        if url == BROKEN_URL:
            raise OSError("simulated fetch failure")
        return PAGES[url]

    return fake


def write_tmp(text: str) -> Path:
    fd, path = tempfile.mkstemp(suffix=".toml")
    with open(fd, "w") as fh:
        fh.write(text)
    return Path(path)


def toml(full_text_line: str = "") -> str:
    return f"""
name = "demo-list"
type = "html_list"
url_template = "{LIST_URL}"
{full_text_line}
"""


def run_with_fake_http(toml_text: str, keyword: str = ""):
    calls: list = []
    original = fc._http_get
    fc._http_get = fake_http_get_factory(calls)
    try:
        collector = ConfigCollector(load_config(write_tmp(toml_text)))
        items = collector.fetch(keyword)
    finally:
        fc._http_get = original
    return items, calls


def test_full_text_defaults_on_and_enriches():
    items, _calls = run_with_fake_http(toml())
    by_url = {i.url: i for i in items}
    # mailto filtered by scheme; duplicate A1 link collapsed.
    assert sorted(by_url) == [A1_URL, A2_URL, BROKEN_URL], sorted(by_url)
    assert "harbour at dawn" in by_url[A1_URL].text
    assert len(by_url[A1_URL].text) > 300
    assert "chess champion" in by_url[A1_URL].text
    assert "quixotic inspector" in by_url[A2_URL].text
    # Anchor text stays the title of record, not the page <title>.
    assert by_url[A1_URL].title == "First Post"


def test_broken_link_keeps_link_only_item():
    items, _calls = run_with_fake_http(toml())
    broken = [i for i in items if i.url == BROKEN_URL]
    assert len(broken) == 1
    assert broken[0].title == "Broken Post"
    assert broken[0].text == ""


def test_full_text_off_skips_article_fetches():
    items, calls = run_with_fake_http(toml("full_text = false"))
    assert len(items) == 3
    assert all(i.text == "" for i in items)
    assert calls == [LIST_URL], calls


def test_keyword_filter_matches_body_text():
    items, _calls = run_with_fake_http(toml(), keyword="quixotic")
    assert [i.url for i in items] == [A2_URL]


def test_full_text_must_be_boolean():
    try:
        load_config(write_tmp(toml('full_text = "yes"')))
    except ConfigError as exc:
        assert "full_text" in str(exc)
        return
    raise AssertionError("expected ConfigError for string full_text")


if __name__ == "__main__":
    tests = [
        (name, fn)
        for name, fn in sorted(globals().items())
        if name.startswith("test_") and callable(fn)
    ]
    failures = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"{len(tests) - failures}/{len(tests)} passed")
    raise SystemExit(1 if failures else 0)
