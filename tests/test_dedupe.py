"""Unit tests for the dedupe hash layer (layer 1)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.dedupe import canonical_url, content_hash, hash_dedupe, normalize_text
from echowatch.models import Item


def make(title: str, url: str, source: str = "hn", ext: str = "1") -> Item:
    return Item(source=source, external_id=ext, title=title, url=url)


def test_exact_duplicate_removed():
    items = [make("Hello World", "https://example.com/a"), make("Hello World", "https://example.com/a")]
    assert len(hash_dedupe(items)) == 1


def test_case_and_punctuation_variants_deduped():
    a = make("AI Agents Are Here!", "https://example.com/a")
    b = make("ai agents are here", "https://example.com/a")
    assert content_hash(a) == content_hash(b)
    assert len(hash_dedupe([a, b])) == 1


def test_tracking_params_ignored():
    a = make("Story", "https://example.com/a?utm_source=x&ref=hn")
    b = make("Story", "https://example.com/a")
    assert canonical_url(a.url) == canonical_url(b.url)
    assert len(hash_dedupe([a, b])) == 1


def test_different_stories_kept():
    items = [make("Story One", "https://example.com/1"), make("Story Two", "https://example.com/2")]
    assert len(hash_dedupe(items)) == 2


def test_same_title_different_url_kept():
    items = [make("Same Title", "https://example.com/1"), make("Same Title", "https://other.com/2")]
    assert len(hash_dedupe(items)) == 2


def test_normalize_text():
    assert normalize_text("  Hello,   WORLD! ") == "hello world"


def test_an_authors_repeat_is_not_a_new_mention():
    # A feed bot re-shares its own link every few hours: each post has its own URL, so the
    # hash differs, but it is the same author saying the same thing - stored once.
    import tempfile

    from echowatch.store import Store

    def post(n: int, author: str, text: str) -> Item:  # as the Bluesky collector stores it: no title, the post in text
        return Item(source="bluesky", external_id=str(n), title="", text=text, url=f"https://bsky.app/post/{n}",
                    author=author)

    with tempfile.TemporaryDirectory() as tmp:
        store = Store(str(Path(tmp) / "t.db"))
        try:
            text = "The Exit Has a Clock On It https://nicheof.one/feed/the-exit"
            assert store.insert(post(1, "bot", text))
            assert not store.insert(post(2, "bot", text + "  "))  # same text, new post id: a repeat
            assert store.insert(post(3, "someone-else", text))  # another person sharing it counts
            assert store.insert(post(4, "bot", "A different headline from the same feed"))  # new text counts
            assert store.insert(post(5, "bot", "thanks!")) and store.insert(post(6, "bot", "thanks!"))  # too short to judge
            assert store.insert(post(7, "", text)) and store.insert(post(8, "", text))  # no author: cannot tell
            assert store.count() == 7
            # titled sources (HN, news) are judged on the title
            story = Item(source="hn", external_id="h1", title="Claude ships a new agent framework today",
                         url="https://news.example/a", author="poster")
            assert store.insert(story)
            assert not store.insert(Item(source="hn", external_id="h2", title=story.title,
                                         url="https://news.example/b", author="poster"))
        finally:
            store.close()
