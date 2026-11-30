"""Tests for the dashboard situation model and pages (echowatch.web).

Real-data style: items are seeded into a temporary store and every
assertion is on a computed number. Page rendering needs Jinja2 (the
optional `web` group, installed in CI); those tests skip without it.

Run with pytest, or directly (no pytest needed):

    python3 tests/test_web_views.py
"""

import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.models import Item
from echowatch.store import Store
from echowatch.web import app as web
from echowatch.web import i18n, views

NOW = datetime(2026, 10, 21, 12, 0, tzinfo=timezone.utc)


def _item(n: int, source: str, title: str, when: datetime, text: str = "") -> Item:
    return Item(source=source, external_id=str(n), title=title,
                url=f"https://example.com/{source}/{n}", author="t", text=text, published_at=when)


def _history(n0: int = 0) -> list[Item]:
    """hn: one mention per day for the 28 days before the 7d window."""
    return [_item(n0 + k, "hn", f"steady story number {k}", NOW - timedelta(days=8 + k))
            for k in range(28)]


def test_decide_thresholds():
    assert views.decide(3, 9.0, 0.9)[0] == "na"  # sample too small beats everything
    assert views.decide(10, 3.0, 0.30)[0] == "alert"
    assert views.decide(10, 3.0, 0.10)[0] == "elevated"  # ratio alone
    assert views.decide(10, 1.0, 0.35)[0] == "elevated"  # negativity alone
    assert views.decide(10, 1.5, 0.0)[0] == "watch"
    assert views.decide(10, 1.0, 0.20)[0] == "watch"
    verdict, reasons = views.decide(10, None, 0.05)
    assert verdict == "calm" and reasons[0][0] == "r_no_baseline"
    assert reasons[-1][0] == "r_calm_neg" and "ratio" not in reasons[-1][1]  # never "0.0x baseline"


def test_new_source_backlog_is_not_a_spike():
    """A source switched on today must not read as a volume spike."""
    items = _history()
    items += [_item(100 + k, "bluesky", "", NOW - timedelta(hours=k), "fresh post")
              for k in range(40)]
    sit = views.situation(items, window="7d", now=NOW)
    assert sit.count == 40
    assert sit.ratio_count == 0
    assert sit.new_sources == [("bluesky", 40)]
    assert sit.verdict == "calm"
    assert sit.reasons[0][0] == "r_new_sources"
    # Evidence quality withholds the baseline points: nothing comparable.
    parts = {k: got for k, got, _mx in sit.confidence_parts}
    assert parts["q_baseline"] == 0


def test_mature_source_spike_fires():
    items = _history()
    # 7 days x 1/day baseline = 7 per window; put 25 "outage" mentions in it.
    items += [_item(200 + k, "hn", "Service outage hits users, problems everywhere",
                    NOW - timedelta(hours=3 * k)) for k in range(25)]
    sit = views.situation(items, window="7d", now=NOW)
    assert abs(sit.baseline_per_window - 7.0) < 1e-9
    assert abs(sit.volume_ratio - 25 / 7.0) < 1e-9
    assert sit.negative_share == 1.0  # every title carries negative lexicon words
    assert sit.verdict == "alert"
    assert sit.stories and sit.stories[0]["size"] == 25


def test_a_young_install_is_not_a_surge():
    # Three days of history at 10 a day (three days before the 24h window, so hn is mature),
    # then an ordinary day of 10. Averaging the 25 unwatched days in as zeros made this
    # read 9.3x baseline - "elevated" for every install's first four weeks.
    items = [_item(1000 + 10 * d + k, "hn", f"routine note {d}-{k}", NOW - timedelta(days=d + 1, hours=k + 1))
             for d in range(3) for k in range(10)]
    items += [_item(2000 + k, "hn", f"routine note today {k}", NOW - timedelta(hours=k)) for k in range(10)]
    sit = views.situation(items, window="24h", now=NOW)
    assert abs(sit.baseline_per_window - 10.0) < 1e-9 and abs(sit.volume_ratio - 1.0) < 1e-9
    assert sit.verdict == "calm"
    # history starting the same day as the window is less than a day: no baseline, not a guess
    late = [_item(3000 + k, "hn", f"routine {k}", NOW - timedelta(hours=k)) for k in range(15)]
    assert views.situation(late, window="24h", now=NOW + timedelta(hours=8)).volume_ratio is None


def test_a_source_added_later_is_not_a_surge():
    # hn has watched for four weeks at 1/day; reddit was added three days ago at 5/day.
    # Today is ordinary for both. Counting reddit's unwatched weeks as zeros made the
    # baseline 1 + 15/28 and the ratio 3.9x ("elevated").
    items = [_item(4000 + k, "hn", f"hn note {k}", NOW - timedelta(days=k + 1, hours=1)) for k in range(28)]
    items += [_item(5000 + 10 * d + k, "reddit", f"reddit note {d}-{k}", NOW - timedelta(days=d + 1, hours=k + 1))
              for d in range(3) for k in range(5)]
    items += [_item(6000, "hn", "hn note today", NOW - timedelta(hours=2))]
    items += [_item(6100 + k, "reddit", f"reddit today {k}", NOW - timedelta(hours=k + 1)) for k in range(5)]
    sit = views.situation(items, window="24h", now=NOW)
    assert abs(sit.baseline_per_window - 6.0) < 1e-9 and abs(sit.volume_ratio - 1.0) < 1e-9
    assert sit.verdict == "calm" and not sit.new_sources


def test_unknown_stays_unknown():
    sit = views.situation([], window="24h", now=NOW)
    assert sit.verdict == "na"
    assert sit.negative_share is None
    assert sit.volume_ratio is None
    assert sit.change_vs_previous is None


def test_display_title_and_excerpt():
    post = _item(1, "bluesky", "", NOW, "<p>Claude &amp; MCP\n\nare here</p>")
    assert views.display_title(post) == "Claude & MCP are here"
    shared = _item(2, "bluesky", "", NOW, "The Exit Has a Clock On It https://nicheof.one/feed/the-exit/ #claude")
    assert views.heading_title(shared) == "The Exit Has a Clock On It #claude"  # the shared link is noise in a heading
    assert "https://nicheof.one" in views.display_title(shared)  # API / CSV keep the full text
    only_link = _item(3, "bluesky", "", NOW, "https://example.com/a")
    assert views.heading_title(only_link) == "https://example.com/a"  # nothing else to show
    titled = _item(4, "hn", "Show HN: https://example.com tool", NOW)
    assert views.heading_title(titled) == "Show HN: https://example.com tool"  # real titles are left alone
    assert views.excerpt("x" * 300, 10).endswith("…")


def test_i18n_covers_every_template_string():
    missing = set()
    for tpl in (Path(web.TEMPLATES_DIR)).glob("*.html"):
        for zh in re.findall(r"t\('([^']+)'\)", tpl.read_text(encoding="utf-8")):
            if re.search(r"[一-鿿]", zh) and zh not in i18n.EN:
                missing.add(zh)
    for word in list(web.VERDICT_WORDS.values()) + list(web.STATUS_WORDS.values()) + list(web.POL_WORDS.values()):
        if word not in i18n.EN:
            missing.add(word)
    assert not missing, f"untranslated: {sorted(missing)}"
    assert set(i18n.REASONS["zh"]) == set(i18n.REASONS["en"])


def _seeded_db(tmp: str) -> str:
    db = str(Path(tmp) / "t.db")
    store = Store(db)
    now = datetime.now(timezone.utc)
    for it in _history():
        it.published_at = now - (NOW - it.published_at)
        store.insert(it)
    for k in range(12):  # twelve people share the same headline (one author posting it twice is a repeat)
        it = _item(500 + k, "hn", "Claude agents ship great tools", now - timedelta(hours=k))
        it.author = f"reader{k}"
        store.insert(it)
    store.close()
    return db


def test_pages_render_both_languages():
    try:
        import jinja2  # noqa: F401
    except ImportError:  # pragma: no cover - web group not installed
        print("skip: jinja2 not installed")
        return
    with tempfile.TemporaryDirectory() as tmp:
        db = _seeded_db(tmp)
        for path, builder, template in web.PAGES:
            for lang in ("zh", "en"):
                html = web.render_page(template, builder(db, lang=lang))
                assert "None" not in re.sub(r"<[^>]+>", " ", html), (path, lang)
                assert ("<html lang=\"en\"" in html) == (lang == "en")
        ov = web.overview_page(db, lang="en", window="7d")
        assert ov["sit"].count == 12  # history sits before the 7d window
        page = web.render_page("overview.html", ov)
        assert ">Watch<" in page or ">Calm<" in page or ">Elevated<" in page or ">Alert<" in page
        hits = web.mentions_page(db, q="claude")
        assert len(hits["rows"]) == 12
        assert "<mark>Claude</mark>" in hits["rows"][0]["title"]
        assert web.mentions_page(db, pol="pos")["rows"]  # "great" is a positive lexicon word
        # HTML in stored text is escaped, never injected.
        store = Store(db)
        store.insert(_item(999, "hn", "<script>alert(1)</script> claude", datetime.now(timezone.utc)))
        store.close()
        rows = web.mentions_page(db, q="claude")["rows"]
        assert all("<script>" not in r["title"] for r in rows)


def test_story_clustering_reads_only_the_newest_mentions_and_says_so():
    """The demo's front page timed out at 7,000 mentions: clustering cost grows with the square of its input."""
    seen: list[int] = []
    real = views.cluster_items

    def spy(items, *args, **kwargs):
        seen.append(len(items))
        return real(items, *args, **kwargs)

    n = views.STORY_LIMIT + 50
    items = [_item(k, "hn", f"Acme story {k % 7} update", NOW - timedelta(minutes=k)) for k in range(n)]
    views._STORY_CACHE.clear()  # clusters are memoised by mention id; another test may have used the same ids
    views.cluster_items = spy
    try:
        sit = views.situation(items, window="7d", now=NOW)
        small = views.situation(items[:20], window="7d", now=NOW)
    finally:
        views.cluster_items = real
    assert seen == [views.STORY_LIMIT, 20]
    assert sit.count == n  # the verdict still counts every mention
    assert sit.stories_from == (views.STORY_LIMIT, n) and small.stories_from is None
    newest = {i.external_id for i in items[:views.STORY_LIMIT]}
    assert all(t in {i.title for i in items if i.external_id in newest} for c in sit.stories for t in c["titles"])

    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")
        store = Store(db)
        now = datetime.now(timezone.utc)
        for k in range(n):
            store.insert(_item(k, "hn", f"Acme story {k % 7} update number {k}", now - timedelta(minutes=k)))
        store.close()
        from echowatch.web import pages
        ctx = pages.overview_page(db, lang="en")
        html = web.render_page("overview.html", {**ctx, "me": None, "flash": "", "flash_error": False})
        assert f"Stories are drawn from the newest {views.STORY_LIMIT} / {n}" in " ".join(html.split())


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_web_views: {len(tests)}/{len(tests)} PASS")
