"""Workspace state tests: subscriptions, mutes, triage, alert rules, annotations.

Run with pytest, or directly: python3 tests/test_workspace.py
"""

import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.models import Item
from echowatch.workspace import (
    AlertRule,
    Subscription,
    Workspace,
    split_terms,
    term_in,
)


def _item(title: str, text: str = "", author: str = "a", source: str = "hn") -> Item:
    return Item(source=source, external_id=title, title=title, url="u", author=author, text=text)


def _raises(fn, exc=ValueError) -> None:
    try:
        fn()
    except exc:
        return
    raise AssertionError(f"expected {exc.__name__}")


def test_split_terms_and_term_matching():
    assert split_terms("Acme,  Acme AI\nacme ，品牌、x") == ["Acme", "Acme AI", "品牌", "x"]
    assert term_in("acme", "the acme launch")
    assert not term_in("acme", "acmesoft launch")  # whole word only for Latin
    assert term_in("acme ai", "new acme ai model")
    assert term_in("品牌", "这个品牌很好")  # substring for CJK
    assert not term_in("", "anything")


def test_subscription_any_all_exclude_sources():
    sub = Subscription(None, "Acme", any_terms=["acme", "acme.com"], all_terms=["launch"],
                       exclude_terms=["anvil"], sources=["hn"])
    assert sub.matches(_item("Acme launch day"))
    assert not sub.matches(_item("Acme news"))  # missing must-have
    assert not sub.matches(_item("Acme anvil launch"))  # excluded
    assert not sub.matches(_item("Acme launch", source="rss"))  # source filter
    assert sub.matches(_item("Big launch", text="see acme.com &amp; <b>more</b>"))  # entities/tags stripped
    assert "excluding: anvil" in sub.describe()


def test_subscription_crud_and_validation():
    with tempfile.TemporaryDirectory() as tmp:
        ws = Workspace(str(Path(tmp) / "w.db"))
        _raises(lambda: ws.save_subscription(Subscription(None, "", ["x"])))
        _raises(lambda: ws.save_subscription(Subscription(None, "Empty")))
        s = ws.save_subscription(Subscription(None, "Acme", ["acme"]))
        assert s.id and ws.subscription(s.id).any_terms == ["acme"]
        s.exclude_terms = ["anvil"]
        ws.save_subscription(s)
        assert ws.subscription(s.id).exclude_terms == ["anvil"]
        ws.save_alert_rule(AlertRule(None, s.id))
        ws.delete_subscription(s.id)
        assert ws.subscriptions() == [] and ws.alert_rules() == []  # rules cascade
        ws.close()


def test_mutes_apply_everywhere():
    with tempfile.TemporaryDirectory() as tmp:
        ws = Workspace(str(Path(tmp) / "w.db"))
        ws.add_mute("author", "SpamBot")
        ws.add_mute("term", "giveaway")
        ws.add_mute("term", "giveaway")  # idempotent
        _raises(lambda: ws.add_mute("domain", "x"))
        kept, muted = ws.mutes().apply([
            _item("real news"), _item("free stuff", author="spambot"), _item("Giveaway inside")])
        assert [i.title for i in kept] == ["real news"] and muted == 2
        assert len(ws.mute_rows()) == 2
        ws.close()


def test_triage_upsert_partial_and_clear():
    with tempfile.TemporaryDirectory() as tmp:
        ws = Workspace(str(Path(tmp) / "w.db"))
        ws.set_triage("hn:1", status="todo", tags=["pr", "legal"])
        ws.set_triage("hn:1", note="call back")  # keeps status and tags
        row = ws.triage_map()["hn:1"]
        assert row["status"] == "todo" and row["tags"] == ["pr", "legal"] and row["note"] == "call back"
        ws.set_triage("hn:1", status="done")
        assert ws.triage_map()["hn:1"]["status"] == "done"
        ws.set_triage("hn:1", status="new")  # back to untriaged
        assert "hn:1" not in ws.triage_map()
        _raises(lambda: ws.set_triage("hn:2", status="archived"))
        ws.close()


def test_quiet_hours_and_weekend():
    r = AlertRule(None, None, quiet_start=22, quiet_end=7, tz_offset_hours=8)
    # 2026-10-21 is a Wednesday. 15:00 UTC = 23:00 UTC+8 -> quiet (window crosses midnight)
    assert r.in_quiet(datetime(2026, 10, 21, 15, 0, tzinfo=timezone.utc))
    assert not r.in_quiet(datetime(2026, 10, 21, 2, 0, tzinfo=timezone.utc))  # 10:00 local
    day = AlertRule(None, None, quiet_start=12, quiet_end=13)
    assert day.in_quiet(datetime(2026, 10, 21, 12, 30, tzinfo=timezone.utc))
    weekend = AlertRule(None, None, weekend_mute=True)
    assert weekend.in_quiet(datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc))  # Saturday
    assert not AlertRule(None, None).in_quiet(datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc))


def test_alert_rule_validation_and_annotations():
    with tempfile.TemporaryDirectory() as tmp:
        ws = Workspace(str(Path(tmp) / "w.db"))
        _raises(lambda: ws.save_alert_rule(AlertRule(None, None, min_level="panic")))
        _raises(lambda: ws.save_alert_rule(AlertRule(None, None, quiet_start=24, quiet_end=1)))
        _raises(lambda: ws.add_annotation("21/10/2026", "x"))
        _raises(lambda: ws.add_annotation("2026-10-21", "  "))
        ws.add_annotation("2026-10-21", "launch")
        assert ws.annotations()[0]["label"] == "launch"
        ws.close()


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_workspace: {len(tests)}/{len(tests)} PASS")
