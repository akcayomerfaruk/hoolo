"""Tasks that keep working in the background and may ask questions."""

from __future__ import annotations

import asyncio
from typing import Annotated

from pydantic import Field

from api.protocol import Context, Identifier, Request, RequestError, Router
from core.bus import bus
from core.messages import msg
from memory.long_jobs import (
    answer_long_job_question,
    get_long_job,
    list_long_jobs,
    request_long_job_cancel,
)

router = Router(error_type="long_tasks.error")


class TaskList(Request):
    statuses: list[str] = Field(default_factory=list)
    limit: Annotated[int, Field(ge=1, le=200)] = 100


class TaskRequest(Request):
    job_id: Identifier


class TaskAnswer(TaskRequest):
    question_id: Identifier
    answer: Annotated[str, Field(min_length=1, max_length=4_000)]


@router.on("long_tasks.list")
async def list_all(context: Context, data: TaskList) -> None:
    jobs = await asyncio.to_thread(list_long_jobs, statuses=data.statuses, limit=data.limit)
    await context.reply("long_tasks.list.result", jobs=jobs)


@router.on("long_tasks.get")
async def get_details(context: Context, data: TaskRequest) -> None:
    job = await asyncio.to_thread(get_long_job, data.job_id, include_details=True)
    if job is None:
        raise RequestError(msg("long_task.not_found"))
    await context.reply("long_tasks.get.result", job=job)


@router.on("long_tasks.cancel")
async def cancel(context: Context, data: TaskRequest) -> None:
    job = await asyncio.to_thread(request_long_job_cancel, data.job_id)
    if job is None:
        raise RequestError(msg("long_task.not_cancellable"))
    await context.reply("long_tasks.cancel.result", job=job)
    await context.broadcast("long_task.updated", job=job)


@router.on("long_tasks.answer")
async def answer(context: Context, data: TaskAnswer) -> None:
    text = data.answer.strip()
    if not text:
        raise RequestError(msg("request.invalid"))
    job = await asyncio.to_thread(answer_long_job_question, data.job_id, data.question_id, text)
    if job is None:
        raise RequestError(msg("long_task.question_gone"))
    await context.reply("long_tasks.answer.result", job=job)
    bus.emit("long_tasks.queued", job_id=job["id"])
    await context.broadcast("long_task.updated", job=job)
