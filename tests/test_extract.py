"""Tests for the article extractor (echowatch.extract).

Run with pytest, or directly (no pytest needed):

    python3 tests/test_extract.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.extract import extract_article

FIXTURE = """<!DOCTYPE html>
<html>
<head><title>Fixture Article Title</title></head>
<body>
  <header>
    <nav>
      <p>Home Products Pricing Login Signup NavigationNoise</p>
      <ul><li><a href="/a">MenuLinkAlpha</a></li><li><a href="/b">MenuLinkBeta</a></li></ul>
    </nav>
  </header>
  <aside>
    <p>SidebarNoise: subscribe to our newsletter for unrelated updates and offers.</p>
  </aside>
  <article>
    <h1>Fixture Article Title</h1>
    <p>The monitoring team published its quarterly listening report on Tuesday,
       summarizing brand mentions across five public sources for the period.</p>
    <p>Sentiment improved markedly after the support backlog was cleared, and the
       report credits faster first-response times for the change in tone.</p>
    <p>A third paragraph closes the fixture article with details about the
       methodology, sample sizes, and the confidence interval of the survey.</p>
  </article>
  <footer><p>FooterNoise copyright notice and legal boilerplate live here.</p></footer>
</body>
</html>
"""

QUOTE_STYLE = """<!DOCTYPE html>
<html>
<head><title>Quotes Fixture</title></head>
<body>
  <div class="quote">
    <span class="text">"The world as we have created it is a process of our thinking."</span>
    <span>by <small class="author">Albert Einstein</small></span>
  </div>
  <div class="quote">
    <span class="text">"It is our choices that show what we truly are, far more than our abilities."</span>
    <span>by <small class="author">J.K. Rowling</small></span>
  </div>
</body>
</html>
"""


def test_article_extraction_drops_chrome():
    title, text = extract_article(FIXTURE)
    assert title == "Fixture Article Title", title
    assert "quarterly listening report" in text
    assert "Sentiment improved markedly" in text
    assert "confidence interval of the survey" in text
    for noise in ("NavigationNoise", "MenuLinkAlpha", "SidebarNoise", "FooterNoise"):
        assert noise not in text, f"chrome leaked into body: {noise}"


def test_div_span_content_extracted():
    title, text = extract_article(QUOTE_STYLE)
    assert title == "Quotes Fixture", title
    assert "world as we have created it" in text
    assert "It is our choices" in text


def test_empty_shell_yields_no_body():
    shell = (
        "<html><head><title>App Shell</title></head>"
        '<body><div id="root"></div><script src="/static/app.js"></script></body></html>'
    )
    title, text = extract_article(shell)
    assert title == "App Shell", title
    assert text == "", f"shell should have no body, got: {text!r}"


def test_pure_link_blocks_dropped():
    # Header-box pattern from real pages: a site-title link block and a
    # lone "Login" link block are chrome even outside <nav> elements.
    html = """<html><head><title>Real Page</title></head><body>
      <div class="header-box">
        <div class="col-a">
          <h1><a href="/">SiteTitleLink</a></h1>
        </div>
        <div class="col-b">
          <p>
            <a href="/login">LoginLink</a>
          </p>
        </div>
      </div>
      <p>A genuine paragraph with enough substance to be the page content,
         describing the product update and its rollout schedule in detail.</p>
    </body></html>"""
    _, text = extract_article(html)
    assert "genuine paragraph" in text
    assert "SiteTitleLink" not in text
    assert "LoginLink" not in text


if __name__ == "__main__":
    test_article_extraction_drops_chrome()
    test_div_span_content_extracted()
    test_empty_shell_yields_no_body()
    test_pure_link_blocks_dropped()
    print("test_extract: 4/4 PASS")
