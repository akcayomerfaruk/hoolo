"""When a timed automation runs next."""

from __future__ import annotations

import datetime as dt
from typing import Any

from automations.model import IntervalTrigger, OnceTrigger, ScheduleTrigger


def next_run(trigger: Any, after: dt.datetime) -> dt.datetime | None:
    """The first moment strictly after `after` (UTC), or None for other triggers."""
    if isinstance(trigger, OnceTrigger):
        moment = dt.datetime.fromisoformat(trigger.at)
        return moment if moment > after else None
    if isinstance(trigger, IntervalTrigger):
        return after + dt.timedelta(minutes=trigger.minutes)
    if isinstance(trigger, ScheduleTrigger):
        hour, minute = map(int, trigger.time.split(":"))
        local = after.astimezone()
        for offset in range(8):
            day = local.date() + dt.timedelta(days=offset)
            # A naive local time gets the offset that is valid on that day, so
            # "09:00" stays 09:00 when daylight saving time changes.
            moment = dt.datetime.combine(day, dt.time(hour, minute)).astimezone()
            if day.weekday() in trigger.days and moment > after:
                return moment.astimezone(dt.UTC)
    return None
