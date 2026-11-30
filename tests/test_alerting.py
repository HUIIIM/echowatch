"""Graded alerting tests: levels, dedupe, escalation, quiet hours, payloads.

Webhook delivery is a stub (no network). Run with pytest, or directly:
python3 tests/test_alerting.py
"""

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch import alerting
from echowatch.models import Item
from echowatch.workspace import AlertRule, Subscription, Workspace

NOW = datetime(2026, 10, 21, 12, 0, tzinfo=timezone.utc)  # a Wednesday


def _items(burst: int, negative: bool) -> list[Item]:
    """One acme mention a day for 28 days of history, then `burst` in the last 24h."""
    out = [Item("hn", f"h{k}", f"acme steady update {k}", f"https://x/h{k}",
                published_at=NOW - timedelta(days=2 + k)) for k in range(28)]
    word = "outage failure problems" if negative else "update"
    out += [Item("hn", f"b{k}", f"acme {word} {k}", f"https://x/b{k}",
                 published_at=NOW - timedelta(hours=k % 20)) for k in range(burst)]
    return out


class _Post:
    def __init__(self, status=200, exc=None):
        self.calls, self.status, self.exc = [], status, exc

    def __call__(self, url, payload):
        self.calls.append((url, payload))
        if self.exc:
            raise self.exc
        return self.status


def _ws(tmp: str) -> tuple[Workspace, int]:
    ws = Workspace(str(Path(tmp) / "a.db"))
    sub = ws.save_subscription(Subscription(None, "Acme", ["acme"]))
    return ws, sub.id


def test_levels_dedupe_and_escalation():
    with tempfile.TemporaryDirectory() as tmp:
        ws, sid = _ws(tmp)
        ws.save_alert_rule(AlertRule(None, sid, min_level="watch", webhook_url="https://hook"))
        post = _Post()
        # 6 mentions vs baseline 1/day -> elevated (ratio >= 2; sample >= 5)
        out = alerting.evaluate(_items(6, False), ws, now=NOW, post=post)
        assert [o.outcome for o in out] == ["delivered"] and out[0].level == "elevated"
        payload = post.calls[0][1]
        assert payload["level"] == "elevated" and payload["scope"] == "Acme"
        assert payload["reasons"] and payload["caliber"].startswith("sentiment")
        assert [c["tool"] for c in payload["next_calls"]] == ["situation", "search_mentions", "triage_mention"]
        assert payload["next_calls"][0]["args"]["subscription"] == "Acme"
        # same level an hour later: deduped, not re-sent
        out = alerting.evaluate(_items(6, False), ws, now=NOW + timedelta(hours=1), post=post)
        assert out[0].outcome == "deduped" and len(post.calls) == 1
        # escalation to alert (volume + negativity) breaks through dedupe
        out = alerting.evaluate(_items(8, True), ws, now=NOW + timedelta(hours=2), post=post)
        assert out[0].level == "alert" and out[0].outcome == "delivered" and len(post.calls) == 2
        log = ws.alert_log()
        assert [e["outcome"] for e in log] == ["delivered", "deduped", "delivered"]
        ws.close()


def test_below_level_quiet_recorded_failed():
    with tempfile.TemporaryDirectory() as tmp:
        ws, sid = _ws(tmp)
        ws.save_alert_rule(AlertRule(None, sid, min_level="alert", webhook_url="https://hook"))
        out = alerting.evaluate(_items(6, False), ws, now=NOW, post=_Post())
        assert out[0].outcome == "below_level" and ws.alert_log() == []  # board shows it, log doesn't
        ws.close()
    with tempfile.TemporaryDirectory() as tmp:
        ws, sid = _ws(tmp)
        ws.save_alert_rule(AlertRule(None, sid, min_level="watch", webhook_url="https://hook",
                                     quiet_start=11, quiet_end=13))
        post = _Post()
        assert alerting.evaluate(_items(6, False), ws, now=NOW, post=post)[0].outcome == "held_quiet"
        assert post.calls == []
        ws.close()
    with tempfile.TemporaryDirectory() as tmp:
        ws, sid = _ws(tmp)
        ws.save_alert_rule(AlertRule(None, sid, min_level="watch"))
        assert alerting.evaluate(_items(6, False), ws, now=NOW)[0].outcome == "recorded"
        ws.close()
    with tempfile.TemporaryDirectory() as tmp:
        ws, sid = _ws(tmp)
        ws.save_alert_rule(AlertRule(None, sid, min_level="watch", webhook_url="https://hook"))
        out = alerting.evaluate(_items(6, False), ws, now=NOW, post=_Post(exc=OSError("down")))
        assert out[0].outcome == "failed" and "OSError" in out[0].detail
        out = alerting.evaluate(_items(6, False), ws, now=NOW, post=_Post(status=500))
        assert out[0].outcome == "failed"  # a failure never counts as delivered for dedupe
        ws.close()


def test_slack_payload_and_mutes_and_board():
    with tempfile.TemporaryDirectory() as tmp:
        ws, sid = _ws(tmp)
        ws.save_alert_rule(AlertRule(None, sid, min_level="watch", webhook_url="https://hook",
                                     payload_format="slack"))
        post = _Post()
        alerting.evaluate(_items(6, False), ws, now=NOW, post=post, base_url="http://box:8321")
        text = post.calls[0][1]["text"]
        assert text.startswith("*[EchoWatch]") and "Acme" in text and "http://box:8321/alerts" in text
        # muting the burst term removes the burst: the level drops
        ws.add_mute("term", "update")
        board = {r["scope"]: r["situation"].verdict for r in alerting.current_levels(_items(6, False), ws, NOW)}
        assert board["Acme"] in ("calm", "na")
        ws.close()


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_alerting: {len(tests)}/{len(tests)} PASS")
