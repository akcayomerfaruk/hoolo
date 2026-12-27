"""Watches for triggers and runs automations while Hoolo is open."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from typing import Any

from automations import store
from automations.model import AppTrigger, BatteryTrigger, FolderTrigger, describe_step
from automations.sensors import Sensors, matches_extension, program_is_open
from automations.steps import StepFailed, StepRunner
from automations.store import Automation
from core.bus import bus
from core.messages import text

logger = logging.getLogger(__name__)

TICK_SECONDS = 1.0
PROGRAM_TICKS, FOLDER_TICKS, BATTERY_TICKS = 3, 5, 30
# After sleep or a restart, a slightly late run is still welcome; an old one is not.
GRACE_SECONDS = 15 * 60
BATTERY_MARGIN = 3


class AutomationEngine:
    def __init__(self, runner: StepRunner, *, sensors: Sensors | None = None, tick: float = TICK_SECONDS) -> None:
        self.runner = runner
        self._sensors = sensors or Sensors()
        self._tick = tick
        self._loop_task: asyncio.Task[None] | None = None
        self._runs: dict[str, asyncio.Task[None]] = {}
        # What was seen last time, per automation. The first look never triggers.
        self._programs: dict[str, bool] = {}
        self._folders: dict[str, tuple[set[str], dict[str, tuple[int, float]]]] = {}
        self._battery_low: dict[str, bool] = {}

    async def start(self) -> None:
        if self._loop_task and not self._loop_task.done():
            return
        interrupted = await asyncio.to_thread(store.recover_interrupted)
        if interrupted:
            logger.warning("Yarım kalan %s otomasyon çalışması kapatıldı.", interrupted)
        await self._start_all("startup")
        self._loop_task = asyncio.create_task(self._watch(), name="hoolo-automations")

    async def stop(self) -> None:
        tasks = [task for task in (self._loop_task, *self._runs.values()) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._loop_task = None

    async def alarm_dismissed(self) -> None:
        await self._start_all("alarm")

    async def run_now(self, automation_id: str) -> Automation:
        automation = await asyncio.to_thread(store.get, automation_id)
        if not self._launch(automation, "manual"):
            raise ValueError(text("Bu otomasyon zaten çalışıyor.", "This automation is already running."))
        return automation

    def cancel(self, automation_id: str) -> bool:
        task = self._runs.get(automation_id)
        return bool(task and not task.done() and task.cancel())

    def forget(self, automation_id: str) -> None:
        """Start observing from scratch after an automation was changed."""
        for memory in (self._programs, self._folders, self._battery_low):
            memory.pop(automation_id, None)

    def running(self) -> list[str]:
        return [identifier for identifier, task in self._runs.items() if not task.done()]

    async def _start_all(self, kind: str) -> None:
        for automation in await asyncio.to_thread(store.list_all, enabled_only=True):
            if automation.draft.trigger.kind == kind:
                self._launch(automation, kind)

    async def _watch(self) -> None:
        count = 0
        while True:
            try:
                await self.check(count)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Otomasyonlar denetlenemedi.")
            count += 1
            await asyncio.sleep(self._tick)

    async def check(self, tick: int = 0) -> None:
        """One look at the clock and, less often, at programs, folders and the battery."""
        for automation, late in await asyncio.to_thread(store.claim_due):
            if late > GRACE_SECONDS:
                await asyncio.to_thread(self._record_missed, automation)
            else:
                self._launch(automation, automation.draft.trigger.kind)
        checks: tuple[tuple[int, type, Callable[[list[Automation]], list[tuple[Automation, dict[str, str]]]]], ...] = (
            (PROGRAM_TICKS, AppTrigger, self._opened_programs),
            (FOLDER_TICKS, FolderTrigger, self._new_files),
            (BATTERY_TICKS, BatteryTrigger, self._low_battery),
        )
        pending = [(kind, check) for every, kind, check in checks if tick % every == 0]
        if not pending:
            return
        automations = await asyncio.to_thread(store.list_all, enabled_only=True)
        for kind, check in pending:
            watched = [item for item in automations if isinstance(item.draft.trigger, kind)]
            for automation, values in await asyncio.to_thread(check, watched) if watched else []:
                self._launch(automation, automation.draft.trigger.kind, values)

    def _opened_programs(self, watched: list[Automation]) -> list[tuple[Automation, dict[str, str]]]:
        programs = self._sensors.open_programs()
        fired: list[tuple[Automation, dict[str, str]]] = []
        for automation in watched:
            trigger = automation.draft.trigger
            if not isinstance(trigger, AppTrigger):
                continue
            is_open = program_is_open(trigger.name, programs)
            if is_open and self._programs.get(automation.id) is False:
                fired.append((automation, {}))
            self._programs[automation.id] = is_open
        return fired

    def _new_files(self, watched: list[Automation]) -> list[tuple[Automation, dict[str, str]]]:
        fired = []
        for automation in watched:
            trigger = automation.draft.trigger
            if not isinstance(trigger, FolderTrigger):
                continue
            current = self._sensors.files(trigger.path)
            if automation.id not in self._folders:
                self._folders[automation.id] = (set(current), current)
                continue
            known, previous = self._folders[automation.id]
            # A file counts once it kept its size between two looks: the copy is finished.
            finished = {name for name, details in current.items() if previous.get(name) == details}
            arrived = sorted(name for name in finished - known if matches_extension(name, trigger.extensions))
            self._folders[automation.id] = ((known & set(current)) | finished, current)
            if arrived:
                names = ", ".join(arrived[:5]) + (f" (+{len(arrived) - 5})" if len(arrived) > 5 else "")
                fired.append((automation, {"dosya": names, "file": names}))
        return fired

    def _low_battery(self, watched: list[Automation]) -> list[tuple[Automation, dict[str, str]]]:
        state = self._sensors.battery()
        if state is None:
            return []
        percent, plugged = state
        fired: list[tuple[Automation, dict[str, str]]] = []
        for automation in watched:
            trigger = automation.draft.trigger
            if not isinstance(trigger, BatteryTrigger):
                continue
            if plugged or percent > trigger.below + BATTERY_MARGIN:
                self._battery_low[automation.id] = False
            elif percent <= trigger.below and not self._battery_low.get(automation.id, False):
                self._battery_low[automation.id] = True
                fired.append((automation, {}))
        return fired

    @staticmethod
    def _record_missed(automation: Automation) -> None:
        run_id = store.start_run(automation.id, automation.draft.trigger.kind)
        store.finish_run(run_id, "missed", [])
        bus.emit(
            "automation.missed",
            automation_id=automation.id,
            title=automation.draft.title,
            message=text(
                f"'{automation.draft.title}' zamanı geldiğinde Hoolo kapalıydı.",
                f"Hoolo was closed when '{automation.draft.title}' was due.",
            ),
        )

    def _launch(self, automation: Automation, reason: str, values: dict[str, str] | None = None) -> bool:
        running = self._runs.get(automation.id)
        if running and not running.done():
            return False
        task = asyncio.create_task(self._run(automation, reason, values or {}), name=f"hoolo-auto-{automation.id}")
        self._runs[automation.id] = task
        return True

    async def _run(self, automation: Automation, reason: str, values: dict[str, str]) -> None:
        details = {"automation_id": automation.id, "title": automation.draft.title}
        results: list[dict[str, Any]] = []
        # Without a pause: cancelled in between, the run would stay unfinished in the list for good.
        run_id = store.start_run(automation.id, reason)
        bus.emit("automation.started", **details, reason=reason)
        status = "failed"
        try:
            for step in automation.draft.steps:
                try:
                    message, succeeded = await self.runner.run(step, values), True
                except StepFailed as exc:
                    message, succeeded = str(exc), False
                except Exception:
                    logger.exception("Otomasyon adımı beklenmedik biçimde durdu: %s", step.kind)
                    message, succeeded = (
                        text("Beklenmeyen bir sorun oluştu.", "Something unexpected went wrong."),
                        False,
                    )
                results.append({"step": describe_step(step), "ok": succeeded, "message": message[:4000]})
            status = "completed" if any(item["ok"] for item in results) else "failed"
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        finally:
            with contextlib.suppress(Exception):
                store.finish_run(run_id, status, results)
            bus.emit(f"automation.{status}", **details, results=results)
