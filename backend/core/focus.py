"""Working in rounds: a time to concentrate, then a break. Lives only as long as Hoolo runs."""

from __future__ import annotations

import datetime as dt
import threading
from dataclasses import asdict, dataclass, replace
from typing import Any, Literal

from core.bus import EventBus, bus
from core.messages import text

Phase = Literal["idle", "focus", "break"]
# The clock is looked at this often, so that a sleeping computer cannot stretch a round.
_LOOK_EVERY = 5.0


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


@dataclass(frozen=True)
class Focus:
    phase: Phase = "idle"
    goal: str = ""
    minutes: int = 25
    break_minutes: int = 5
    round: int = 0
    rounds: int = 1
    started_at: str | None = None
    ends_at: str | None = None


class FocusTimer:
    def __init__(self, events: EventBus = bus, look_every: float = _LOOK_EVERY) -> None:
        self._events = events
        self._look_every = look_every
        self._focus = Focus()
        self._lock = threading.RLock()
        self._stop = threading.Event()

    @property
    def focus(self) -> Focus:
        return self._focus

    def public(self) -> dict[str, Any]:
        return asdict(self._focus)

    def start(self, minutes: int = 25, break_minutes: int = 5, rounds: int = 1, goal: str = "") -> Focus:
        if not 1 <= minutes <= 180 or not 1 <= break_minutes <= 60 or not 1 <= rounds <= 12:
            raise ValueError(
                text(
                    "Odak 1-180, mola 1-60 dakika ve en fazla 12 tur olabilir.",
                    "Focus can last 1-180 and a break 1-60 minutes, with up to 12 rounds.",
                )
            )
        with self._lock:
            self._stop.set()
            self._stop = threading.Event()
            chosen = Focus(
                goal=" ".join(goal.split())[:120], minutes=minutes, break_minutes=break_minutes, rounds=rounds
            )
            self._enter(replace(chosen, phase="focus", round=1), "started")
            threading.Thread(target=self._run, args=(self._stop,), name="hoolo-focus", daemon=True).start()
            return self._focus

    def stop(self) -> None:
        with self._lock:
            self._stop.set()
            if self._focus.phase != "idle":
                self._enter(replace(self._focus, phase="idle"), "stopped")

    def _enter(self, focus: Focus, change: str) -> None:
        length = {"focus": focus.minutes, "break": focus.break_minutes, "idle": 0}[focus.phase]
        now = _now()
        ends = (now + dt.timedelta(minutes=length)).isoformat(timespec="seconds") if length else None
        self._focus = replace(focus, started_at=now.isoformat(timespec="seconds") if length else None, ends_at=ends)
        self._events.emit("focus.changed", focus=self.public(), change=change)

    def _run(self, stop: threading.Event) -> None:
        while True:
            ends = self._focus.ends_at
            left = (dt.datetime.fromisoformat(ends) - _now()).total_seconds() if ends else 0
            if left > 0:
                if stop.wait(min(left, self._look_every)):
                    return
                continue
            with self._lock:
                if stop.is_set() or not self._advance():
                    return

    def _advance(self) -> bool:
        """Go on with what comes next; False when all rounds are done."""
        current = self._focus
        if current.phase == "focus" and current.round >= current.rounds:
            self._enter(replace(current, phase="idle"), "finished")
            return False
        if current.phase == "focus":
            self._enter(replace(current, phase="break"), "break")
        else:
            self._enter(replace(current, phase="focus", round=current.round + 1), "resumed")
        return True


focus_timer = FocusTimer()
