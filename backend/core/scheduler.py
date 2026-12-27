"""Async scheduler that claims and executes persistent jobs."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from core.bus import bus
from memory.jobs import claim_due_jobs, finish_job_run, recover_interrupted_jobs

logger = logging.getLogger(__name__)
JobHandler = Callable[[dict[str, Any]], Awaitable[str | None]]


class SchedulerService:
    def __init__(self, *, poll_interval: float = 1.0) -> None:
        self._poll_interval = max(0.05, poll_interval)
        self._handlers: dict[str, JobHandler] = {}
        self._stop_event = asyncio.Event()
        self._runner: asyncio.Task[None] | None = None
        self._executions: set[asyncio.Task[None]] = set()

    def register_handler(self, kind: str, handler: JobHandler) -> None:
        if not kind or kind in self._handlers:
            raise ValueError(f"İş handler kaydı geçersiz veya yineleniyor: {kind}")
        self._handlers[kind] = handler

    async def start(self) -> None:
        if self._runner and not self._runner.done():
            return
        recovered = await asyncio.to_thread(recover_interrupted_jobs)
        if recovered:
            logger.warning("Yarım kalan %s zamanlanmış iş yeniden kuyruğa alındı.", recovered)
        self._stop_event.clear()
        self._runner = asyncio.create_task(self._run(), name="hoolo-scheduler")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._runner:
            await self._runner
        self._runner = None
        if self._executions:
            done, pending = await asyncio.wait(self._executions, timeout=5)
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            self._executions.difference_update(done | pending)

    async def run_due_once(self) -> int:
        jobs = await asyncio.to_thread(claim_due_jobs)
        for job in jobs:
            task = asyncio.create_task(self._execute(job), name=f"hoolo-job-{job['id']}")
            self._executions.add(task)
            task.add_done_callback(self._executions.discard)
        return len(jobs)

    async def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.run_due_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Zamanlanmış iş döngüsü başarısız oldu.")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._poll_interval)

    async def _execute(self, job: dict[str, Any]) -> None:
        bus.emit("job.triggered", job=job)
        handler = self._handlers.get(job["kind"])
        try:
            if handler is None:
                raise RuntimeError(f"'{job['kind']}' iş türü için handler bulunamadı.")
            result = await handler(job)
        except asyncio.CancelledError:
            # Leave the persistent row running. Startup recovery marks the run
            # interrupted and requeues it instead of losing the user's job.
            raise
        except Exception as exc:
            logger.exception("Zamanlanmış iş başarısız oldu: %s", job["id"])
            updated = await asyncio.to_thread(
                finish_job_run,
                job["id"],
                job["run_id"],
                outcome="failed",
                result_summary=str(exc),
            )
            bus.emit("job.failed", job=updated or job, message=str(exc))
        else:
            summary = result or ""
            updated = await asyncio.to_thread(
                finish_job_run,
                job["id"],
                job["run_id"],
                outcome="completed",
                result_summary=summary,
            )
            bus.emit("job.completed", job=updated or job, result=summary)
