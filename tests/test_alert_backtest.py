"""Alert rule replay: what a rule would have sent, with the live rules, no hindsight, no side effects."""

from __future__ import annotations

import sys
import tempfile
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from echowatch import alerting  # noqa: E402
from echowatch.store import Store  # noqa: E402
from echowatch.workspace import AlertRule, Workspace  # noqa: E402
from test_customer_ops import NOW, _app, _items, _request  # noqa: E402


def test_backtest_finds_the_burst_and_applies_live_rules():
    ws = Workspace(str(Path(tempfile.mkdtemp()) / "w.db"))
    rule = AlertRule(id=None, subscription_id=None, min_level="watch")
    r = alerting.backtest(_items(), ws, rule, now=NOW)
    assert r["checks"] == 30 * 24 + 1
    assert [(f["at"], f["level"]) for f in r["fires"]] == [(NOW - timedelta(hours=1), "elevated")]
    assert r["deduped"] == 1  # the next hour, same level within 12h: merged, as the live check does
    assert r["day_levels"][-1] == {"day": NOW.date().isoformat(), "level": "elevated"}
    # quiet hours: the same verdicts are held, not sent
    quiet = AlertRule(id=None, subscription_id=None, min_level="watch", quiet_start=0, quiet_end=23)
    q = alerting.backtest(_items(), ws, quiet, now=NOW)
    assert q["fires"] == [] and q["held"] >= 1
    # no hindsight: replaying up to before the burst sees none of it
    early = alerting.backtest(_items(), ws, rule, now=NOW - timedelta(days=1))
    assert early["fires"] == []
    # a stricter rule stays silent
    assert alerting.backtest(_items(), ws, AlertRule(id=None, subscription_id=None, min_level="alert"), now=NOW)["fires"] == []
    ws.close()


def test_replay_section_on_alerts_page_logs_nothing():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "a.db")
        store = Store(db)
        for it in _items():
            store.insert(it)
        store.close()
        ws = Workspace(db)
        rule_id = ws.save_alert_rule(AlertRule(id=None, subscription_id=None, min_level="watch")).id
        ws.close()
        app = _app(db)
        if app is None:
            return
        page = _request(app, "GET", "/alerts")[2].decode()
        assert f"backtest={rule_id}" in page
        page = _request(app, "GET", f"/alerts?backtest={rule_id}")[2].decode()
        assert 'id="replay"' in page and "不推送、不记录" in page and "daystrip" in page
        ws = Workspace(db)
        assert ws.alert_log(50) == []  # a replay sends and records nothing
        ws.close()
        assert 'id="replay"' not in _request(app, "GET", "/alerts?backtest=999")[2].decode()


if __name__ == "__main__":
    test_backtest_finds_the_burst_and_applies_live_rules()
    test_replay_section_on_alerts_page_logs_nothing()
    print("test_alert_backtest: 2/2 PASS")
