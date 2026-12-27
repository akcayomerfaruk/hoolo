"""Shows what Hoolo is doing on the screen, and stops it."""

from __future__ import annotations

from dataclasses import asdict

from api.protocol import Context, Request, Router
from core.screen_control import screen_control

router = Router(error_type="screen_control.error")


@router.on("screen_control.get")
async def get(context: Context, data: Request) -> None:
    control = screen_control.control
    await context.reply("screen_control.get.result", control=asdict(control) if control else None)


@router.on("screen_control.stop")
async def stop(context: Context, data: Request) -> None:
    await context.reply("screen_control.stop.result", stopped=screen_control.stop())
