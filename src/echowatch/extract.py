"""Article text extraction from HTML, standard library only (rows C5/C3).

Turns a fetched page - raw or rendered - into (title, body_text):

- chrome is stripped: script/style/nav/aside/footer/form/button subtrees
  never contribute text;
- text is harvested from block containers (p, div, li, blockquote, pre,
  td, section, article, main, figure) by innermost container, so both
  classic <article><p> markup and script-built DOMs (quote text in
  <div><span>, etc.) yield their content;
- if the page has an <article> (or <main>) with substantial text, blocks
  outside it are discarded - that is where sidebars and "related stories"
  live;
- link-dense short blocks (navigation lists, tag clouds) are dropped by a
  link-ratio filter.

No third-party parser (no BeautifulSoup/lxml/readability): html.parser
and a small frame stack are enough at this scale, and the zero-dependency
core stays zero-dependency.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

_WS = re.compile(r"\s+")

#: Subtrees that never contribute article text.
SKIP_TAGS = {
    "script",
    "style",
    "noscript",
    "template",
    "iframe",
    "svg",
    "form",
    "button",
    "select",
    "textarea",
    "nav",
    "aside",
    "footer",
}

#: Elements whose text is harvested as blocks.
CONTAINER_TAGS = {
    "p",
    "div",
    "li",
    "blockquote",
    "pre",
    "td",
    "section",
    "article",
    "main",
    "figure",
}

#: Elements with no closing tag (never pushed on the stack).
VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}

#: Minimum paragraph characters for <article>/<main> to be trusted as the
#: content scope (below this, fall back to the whole body).
_SCOPE_MIN_CHARS = 200

#: A block shorter than this whose text is mostly link text is chrome.
_LINK_BLOCK_MAX_CHARS = 160
_LINK_RATIO_MAX = 0.65


def _clean(text: str) -> str:
    return _WS.sub(" ", text).strip()


class _Block:
    __slots__ = ("scope", "parts", "link_chars", "total_chars")

    def __init__(self, scope: str) -> None:
        self.scope = scope  # "article" | "main" | "body"
        self.parts: list[str] = []
        self.link_chars = 0
        self.total_chars = 0

    def text(self) -> str:
        return _clean(" ".join(self.parts))


class _Frame:
    __slots__ = ("tag", "in_article", "in_main", "block")

    def __init__(self, tag: str, in_article: bool, in_main: bool) -> None:
        self.tag = tag
        self.in_article = in_article
        self.in_main = in_main
        self.block: _Block | None = None


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[_Frame] = []
        self.skip_depth = 0
        self.a_depth = 0
        self.blocks: list[_Block] = []
        self.title_text = ""
        self.og_title = ""
        self.h1_text = ""
        self._in_title = False
        self._in_h1 = False
        self._h1_done = False

    # -- element handling -------------------------------------------------
    def handle_starttag(self, tag: str, attrs: list) -> None:
        attr = dict(attrs)
        if tag == "meta":
            prop = attr.get("property") or attr.get("name") or ""
            if prop in ("og:title", "twitter:title") and attr.get("content"):
                self.og_title = self.og_title or attr["content"].strip()
            return
        if tag in VOID_TAGS:
            return
        if tag in SKIP_TAGS:
            self.skip_depth += 1
        if tag == "a":
            self.a_depth += 1
        if tag == "title":
            self._in_title = True
        if tag == "h1" and not self._h1_done:
            self._in_h1 = True

        parent = self.stack[-1] if self.stack else None
        frame = _Frame(
            tag,
            in_article=(parent.in_article if parent else False) or tag == "article",
            in_main=(parent.in_main if parent else False) or tag == "main",
        )
        if tag in CONTAINER_TAGS and self.skip_depth == 0:
            scope = (
                "article" if frame.in_article else "main" if frame.in_main else "body"
            )
            frame.block = _Block(scope)
        self.stack.append(frame)

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        # Self-closing elements carry no text; only <meta> matters.
        if tag == "meta":
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP_TAGS and self.skip_depth > 0:
            self.skip_depth -= 1
        if tag == "a" and self.a_depth > 0:
            self.a_depth -= 1
        if tag == "title":
            self._in_title = False
        if tag == "h1":
            self._in_h1 = False
            self._h1_done = True
        # Pop up to and including the matching frame (tolerates misnesting).
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i].tag == tag:
                for frame in reversed(self.stack[i:]):
                    self._finalize(frame)
                del self.stack[i:]
                break

    def _finalize(self, frame: _Frame) -> None:
        if frame.block is not None and frame.block.text():
            self.blocks.append(frame.block)
        frame.block = None

    # -- character data ----------------------------------------------------
    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_text += data
            return
        if self.skip_depth > 0:
            return
        if self._in_h1:
            self.h1_text += data
        if not data.strip():
            # Pure formatting whitespace between elements: word separation
            # is restored when block parts are joined, and counting these
            # chunks would dilute the link-ratio filter below.
            return
        # Attribute the text to the innermost open container.
        for frame in reversed(self.stack):
            if frame.block is not None:
                frame.block.parts.append(data)
                frame.block.total_chars += len(data.strip())
                if self.a_depth > 0:
                    frame.block.link_chars += len(data.strip())
                break

    def finish(self) -> None:
        """Finalize any blocks left open by unbalanced markup."""
        for frame in reversed(self.stack):
            self._finalize(frame)
        self.stack.clear()


def extract_article(html: str) -> tuple[str, str]:
    """Extract (title, body_text) from an HTML document string.

    Body paragraphs are joined by blank lines. Returns ("", "") shaped
    results gracefully: title falls back <title> -> og:title -> first <h1>;
    body is "" when no article text could be found (e.g. an unrendered
    JavaScript app shell).
    """
    parser = _Extractor()
    parser.feed(html or "")
    parser.close()
    parser.finish()

    title = _clean(parser.title_text) or _clean(parser.og_title) or _clean(parser.h1_text)

    def scope_chars(scope: str) -> int:
        return sum(len(b.text()) for b in parser.blocks if b.scope == scope)

    if scope_chars("article") >= _SCOPE_MIN_CHARS:
        chosen = [b for b in parser.blocks if b.scope == "article"]
    elif scope_chars("main") >= _SCOPE_MIN_CHARS:
        chosen = [b for b in parser.blocks if b.scope == "main"]
    else:
        chosen = parser.blocks

    paragraphs: list[str] = []
    seen: set[str] = set()
    for block in chosen:
        text = block.text()
        if not text or text in seen:
            continue
        seen.add(text)
        if (
            len(text) < _LINK_BLOCK_MAX_CHARS
            and block.total_chars > 0
            and block.link_chars / block.total_chars > _LINK_RATIO_MAX
        ):
            continue  # navigation / tag-cloud chrome
        paragraphs.append(text)

    return title, "\n\n".join(paragraphs)
