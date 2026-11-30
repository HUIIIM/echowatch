# D8 alert end-to-end run - 2026-10-13

Pipeline: `Store(data/listen.db)` -> keyword filter
(`report.weekly.matches_keyword`, token match) ->
`analysis.spike.counts_by_day` -> `detect_spikes` ->
`alerts.observations_from_spikes` -> `alerts.evaluate` ->
`alerts.dispatch` -> `deliver_webhook` (POST JSON) ->
local receiver `http.server` on 127.0.0.1:8799.

## Inputs (real data)

- Store total items: 187
- Items matching keyword `AI`: 110
- Daily series span: 2022-11-22 .. 2026-10-14 (1423 days, zero-filled)

## Spikes detected (caliber = report.weekly.compute_hot_events)

| date | count | baseline | ratio |
|---|---|---|---|
| 2026-10-14 | 23 | 0.0 | 23.0 |
| 2026-10-10 | 20 | 0.0 | 20.0 |
| 2026-10-13 | 13 | 0.0 | 13.0 |
| 2026-10-08 | 4 | 0.0 | 4.0 |
| 2026-02-10 | 2 | 0.0 | 2.0 |
| 2026-02-12 | 2 | 0.0 | 2.0 |
| 2026-07-08 | 2 | 0.0 | 2.0 |

Cross-check: `compute_hot_events(items, keyword='AI')` on the
same data returns the same dates/counts/ratios (verified in-run
during development of analysis/spike.py).

## Rules

- `ai-spike-ratio-high`: metric=spike_ratio threshold=5.0 keyword=AI webhook=set
- `ai-spike-extreme-control`: metric=spike_ratio threshold=100.0 keyword=AI webhook=(none - control)

## Alerts fired: 3

- rule=ai-spike-ratio-high keyword=AI metric=spike_ratio value=23.0 threshold=5.0 -> webhook HTTP 200
- rule=ai-spike-ratio-high keyword=AI metric=spike_ratio value=20.0 threshold=5.0 -> webhook HTTP 200
- rule=ai-spike-ratio-high keyword=AI metric=spike_ratio value=13.0 threshold=5.0 -> webhook HTTP 200

Control rule `ai-spike-extreme-control` (threshold 100.0) fired 0 times, as expected.

## What the receiver actually got: 3 POST(s)

### POST #1 /hook (application/json)

```json
{
  "type": "echowatch.alert",
  "rule": "ai-spike-ratio-high",
  "keyword": "AI",
  "metric": "spike_ratio",
  "value": 23.0,
  "threshold": 5.0,
  "fired_at": "2026-10-14T03:56:54.860439+00:00"
}
```

### POST #2 /hook (application/json)

```json
{
  "type": "echowatch.alert",
  "rule": "ai-spike-ratio-high",
  "keyword": "AI",
  "metric": "spike_ratio",
  "value": 20.0,
  "threshold": 5.0,
  "fired_at": "2026-10-14T03:56:54.860451+00:00"
}
```

### POST #3 /hook (application/json)

```json
{
  "type": "echowatch.alert",
  "rule": "ai-spike-ratio-high",
  "keyword": "AI",
  "metric": "spike_ratio",
  "value": 13.0,
  "threshold": 5.0,
  "fired_at": "2026-10-14T03:56:54.860454+00:00"
}
```

## Verdict

End-to-end live: 3 alert(s) evaluated -> 3 delivered with HTTP 200, receiver captured 3 POST body(ies) verbatim above.
