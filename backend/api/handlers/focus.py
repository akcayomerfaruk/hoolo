"""The focus timer on the home page and in the corner."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from api.protocol import Context, Request, Router
from core.focus import focus_timer

router = Router(error_type="focus.error")


class FocusStart(Request):
    minutes: int = 25
    break_minutes: int = 5
    rounds: int = 1
    goal: Annotated[str, Field(max_length=200)] = ""


@router.on("focus.get")
async def get(context: Context, data: Request) -> None:
    await context.reply("focus.get.result", focus=focus_timer.public())


@router.on("focus.start")
async def start(context: Context, data: FocusStart) -> None:
    focus_timer.start(data.minutes, data.break_minutes, data.rounds, data.goal)
    await context.reply("focus.start.result", focus=focus_timer.public())


@router.on("focus.stop")
async def stop(context: Context, data: Request) -> None:
    focus_timer.stop()
    await context.reply("focus.stop.result", focus=focus_timer.public())
