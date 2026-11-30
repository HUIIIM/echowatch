"""Threshold alerting: rules + delivery (interface stub, logic live).

Division of labour with analysis/spike.py:

- spike.py *detects*: it turns mention counts into Spike signals
  (keyword, count, baseline, ratio). Pure math, no side effects.
- alerts.py *decides and delivers*: it owns AlertRule definitions,
  evaluates signals/metrics against thresholds, and pushes the
  resulting Alerts out to a user-configured webhook URL.

So: spike produces signals; alerts owns rules and delivery.
"""

from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .analysis.spike import Spike

#: Metrics a rule can watch. "spike_ratio"/"volume" come from
#: analysis.spike.Spike; "negative_ratio" will come from
#: analysis.sentiment once it lands.
KNOWN_METRICS = ("spike_ratio", "volume", "negative_ratio")


@dataclass
class AlertRule:
    """One threshold rule: fire when `metric` >= `threshold` in the window."""

    name: str
    metric: str  # one of KNOWN_METRICS
    threshold: float
    window_hours: int = 24
    keyword: str | None = None  # None = applies to every keyword
    webhook_url: str = ""  # delivery target; "" = evaluate only, no push


@dataclass
class Observation:
    """One measured metric value for one keyword."""

    keyword: str
    metric: str
    value: float


@dataclass
class Alert:
    rule: str
    keyword: str
    metric: str
    value: float
    threshold: float
    fired_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict:
        return {
            "rule": self.rule,
            "keyword": self.keyword,
            "metric": self.metric,
            "value": self.value,
            "threshold": self.threshold,
            "fired_at": self.fired_at.isoformat(),
        }


def observations_from_spikes(spikes: list[Spike]) -> list[Observation]:
    """Adapt spike-detector output into alert observations."""
    obs: list[Observation] = []
    for spike in spikes:
        obs.append(Observation(spike.keyword, "spike_ratio", spike.ratio))
        obs.append(Observation(spike.keyword, "volume", float(spike.count)))
    return obs


def evaluate(rules: list[AlertRule], observations: list[Observation]) -> list[Alert]:
    """Return one Alert per (rule, observation) pair at/over threshold."""
    fired: list[Alert] = []
    for rule in rules:
        for obs in observations:
            if obs.metric != rule.metric:
                continue
            if rule.keyword is not None and obs.keyword != rule.keyword:
                continue
            if obs.value >= rule.threshold:
                fired.append(
                    Alert(
                        rule=rule.name,
                        keyword=obs.keyword,
                        metric=obs.metric,
                        value=obs.value,
                        threshold=rule.threshold,
                    )
                )
    return fired


def deliver_webhook(alert: Alert, webhook_url: str, timeout: float = 10.0) -> int:
    """Push one alert to a webhook: POST JSON to the user-configured URL.

    Returns the HTTP status code. The payload is `Alert.to_dict()` plus
    a "type": "echowatch.alert" discriminator so receivers can route it.
    """
    payload = {"type": "echowatch.alert", **alert.to_dict()}
    req = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return int(resp.status)


def dispatch(alerts: list[Alert], rules: list[AlertRule]) -> list[tuple[Alert, int | None]]:
    """Deliver each alert to its rule's webhook (None status = no webhook set)."""
    by_name = {r.name: r for r in rules}
    results: list[tuple[Alert, int | None]] = []
    for alert in alerts:
        rule = by_name.get(alert.rule)
        url = rule.webhook_url if rule else ""
        results.append((alert, deliver_webhook(alert, url) if url else None))
    return results
