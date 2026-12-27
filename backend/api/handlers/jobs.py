"""Reminders, alarms and other scheduled work."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field

from actions.scheduled_tasks import cancel_scheduled_task, update_scheduled_task
from api.connection import manager
from api.protocol import Context, Identifier, Payload, Request, RequestError, Router
from core.bus import bus
from core.desktop_capabilities import desktop_capability
from core.messages import msg
from memory.jobs import create_job, list_jobs

jobs_router = Router(error_type="jobs.error")
alarms_router = Router(error_type="alarm.response.failed")
clock_router = Router(error_type="clock_alarms.error")

CLOCK_TIMEOUT_SECONDS = 12


class JobList(Request):
    statuses: list[str] = Field(default_factory=lambda: ["scheduled", "running"])
    limit: Annotated[int, Field(ge=1, le=200)] = 100


class JobCreate(Request):
    kind: Literal["notification"]
    title: str
    job_payload: dict[str, Any] = Field(default_factory=dict)
    run_at_utc: str
    timezone: str


class JobChanges(Payload):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    title: str | None = None
    job_payload: dict[str, Any] | None = None
    run_at_utc: str | None = None
    timezone: str | None = None


class JobUpdate(Request):
    job_id: Identifier
    changes: JobChanges


class JobCancel(Request):
    job_id: Identifier


class AlarmResponse(Request):
    job_id: Identifier
    action: Literal["dismiss", "snooze"]
    snooze_minutes: Annotated[int, Field(ge=1, le=120)] = 10


@jobs_router.on("jobs.list")
async def list_all(context: Context, data: JobList) -> None:
    jobs = await asyncio.to_thread(list_jobs, statuses=data.statuses, limit=data.limit)
    await context.reply("jobs.list.result", jobs=jobs)


@jobs_router.on("jobs.create")
async def create(context: Context, data: JobCreate) -> None:
    job = await asyncio.to_thread(
        create_job,
        kind=data.kind,
        title=data.title,
        payload=data.job_payload,
        run_at=data.run_at_utc,
        timezone_name=data.timezone,
    )
    await context.reply("jobs.create.result", job=job)
    await context.broadcast("job.created", job=job)


@jobs_router.on("jobs.update")
async def update(context: Context, data: JobUpdate) -> None:
    changes = data.changes
    if not changes.model_fields_set:
        raise RequestError(msg("request.invalid"))
    job = await update_scheduled_task(
        data.job_id,
        title=changes.title,
        payload=changes.job_payload,
        run_at=changes.run_at_utc,
        timezone_name=changes.timezone,
    )
    if job is None:
        raise RequestError(msg("job.not_found"))
    await context.reply("jobs.update.result", job=job)
    await context.broadcast("job.updated", job=job)


@jobs_router.on("jobs.cancel")
async def cancel(context: Context, data: JobCancel) -> None:
    job = await cancel_scheduled_task(data.job_id)
    if job is None:
        raise RequestError(msg("job.not_cancellable"))
    await context.reply("jobs.cancel.result", job=job)
    await context.broadcast("job.updated", job=job)


@alarms_router.on("alarm.respond", correlate=("request_id", "job_id"))
async def respond_to_alarm(_context: Context, data: AlarmResponse) -> None:
    bus.emit(
        "alarm.response",
        request_id=data.request_id,
        job_id=data.job_id,
        action=data.action,
        snooze_minutes=data.snooze_minutes,
    )


@clock_router.on("clock_alarms.list")
async def list_clock_alarms(context: Context, data: Request) -> None:
    # Reading the Clock app drives its window. A stalled read must never delay
    # chat or other requests, so it runs beside the dispatcher.
    manager.spawn(_send_clock_alarms(context))


async def _send_clock_alarms(context: Context) -> None:
    try:
        result = await asyncio.wait_for(
            desktop_capability.list_clock_alarms(),
            timeout=CLOCK_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        await context.reply("clock_alarms.error", message=msg("clock.timeout"))
        return
    if result.get("ok"):
        await context.reply("clock_alarms.list.result", alarms=result.get("alarms", []))
    else:
        await context.reply("clock_alarms.error", message=result.get("message") or msg("clock.failed"))


router = Router().include(jobs_router, alarms_router, clock_router)
