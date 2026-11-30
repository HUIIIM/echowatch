"""Batch scheduling for collectors (single-host, cron-style).

Hosted monitoring suites fan collection out through an MQ task queue:
producers enqueue fetch jobs, a worker fleet consumes them. EchoWatch
runs on one host, so the functional equivalent is a plain schedule
table plus a tick: every source has an interval and a last-run
timestamp, and `run_due()` fires whatever is due. Same behaviour the
user sees (sources refresh on their cadence), zero MQ dependency.

Drive it from system cron, e.g.:

    */5 * * * *  listen tick          # (CLI wiring is a later step)

or from any long-running loop that calls run_due() periodically.
State (last_run_at) is in-memory in this stub; persisting it in a
`schedule_state` table next to `items` is the planned follow-up.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone


@dataclass
class SourceSchedule:
    """Cadence for one collector source."""

    source: str  # collector id, e.g. "hn" (see collectors/)
    interval_minutes: int
    keywords: list[str] = field(default_factory=list)
    last_run_at: datetime | None = None
    enabled: bool = True

    def is_due(self, now: datetime) -> bool:
        if not self.enabled:
            return False
        if self.last_run_at is None:
            return True
        return now - self.last_run_at >= timedelta(minutes=self.interval_minutes)


#: Default cadences; the user edits intervals/keywords in /settings
#: (web dashboard) or in their own config once persistence lands.
DEFAULT_SCHEDULES: list[SourceSchedule] = [
    SourceSchedule(source="hn", interval_minutes=60),
    SourceSchedule(source="rss", interval_minutes=60),
    SourceSchedule(source="gdelt", interval_minutes=240),
    SourceSchedule(source="reddit", interval_minutes=120),
    SourceSchedule(source="bluesky", interval_minutes=120),
]


class Scheduler:
    """Holds the source schedule table and runs whatever is due."""

    def __init__(self, schedules: list[SourceSchedule] | None = None) -> None:
        self.schedules: list[SourceSchedule] = (
            list(schedules) if schedules is not None else list(DEFAULT_SCHEDULES)
        )

    def due(self, now: datetime | None = None) -> list[SourceSchedule]:
        now = now or datetime.now(timezone.utc)
        return [s for s in self.schedules if s.is_due(now)]

    def run_due(
        self,
        run_one: Callable[[SourceSchedule], object],
        now: datetime | None = None,
    ) -> list[str]:
        """Run every due source once; returns the source ids that ran.

        `run_one(schedule)` is caller-supplied and does the actual
        fetch -> dedupe -> store for that source (see cli.cmd_fetch);
        the scheduler only owns cadence and bookkeeping. A source is
        marked run (last_run_at = now) after run_one returns.
        """
        now = now or datetime.now(timezone.utc)
        ran: list[str] = []
        for schedule in self.due(now):
            run_one(schedule)
            schedule.last_run_at = now
            ran.append(schedule.source)
        return ran
