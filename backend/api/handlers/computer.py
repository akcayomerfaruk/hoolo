"""The computer page: sound, screen, windows, file changes and clipboard."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from typing import Annotated, Any, Literal

from pydantic import Field

from api.connection import manager
from api.protocol import Context, Request, RequestError, Router
from desktop import DesktopError, changes, health, power, system, windows
from desktop.apps import app_catalog, open_installed_app
from desktop.clipboard import clipboard_history
from memory import desktop_state

router = Router(error_type="computer.error")

Percent = Annotated[int, Field(ge=0, le=100)]
Name = Annotated[str, Field(min_length=1, max_length=200)]


class VolumeUpdate(Request):
    level: Percent | None = None
    muted: bool | None = None


class BrightnessUpdate(Request):
    level: Percent


class MediaCommand(Request):
    action: Literal["play_pause", "next", "previous", "stop"]


class PowerCommand(Request):
    action: Literal["lock", "sleep", "shutdown", "restart", "cancel"]
    delay_minutes: Annotated[int, Field(ge=1, le=1440)] | None = None


class WindowCommand(Request):
    action: Literal["tile", "minimize_all"]


class NamedRequest(Request):
    name: Name


class UndoRequest(Request):
    operation_id: Annotated[int, Field(gt=0)] | None = None


class ClipboardQuery(Request):
    query: Annotated[str, Field(max_length=200)] = ""


class ClipboardTarget(Request):
    entry_id: Annotated[int, Field(gt=0)]


class HealthRequest(Request):
    topic: Literal["disk", "performance"]


async def _call(function: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    try:
        return await asyncio.to_thread(function, *args, **kwargs)
    except DesktopError as exc:
        raise RequestError(str(exc)) from exc


@router.on("computer.status")
async def status(context: Context, data: Request) -> None:
    async def optional(function: Callable[[], Any]) -> Any:
        with contextlib.suppress(DesktopError, OSError):
            return await asyncio.to_thread(function)
        return None

    volume, brightness, layouts, operations = await asyncio.gather(
        optional(system.get_volume),
        optional(system.get_brightness),
        asyncio.to_thread(desktop_state.list_layouts),
        asyncio.to_thread(desktop_state.list_file_operations),
    )
    await context.reply(
        "computer.status.result",
        volume=volume,
        brightness=brightness,
        layouts=layouts,
        file_operations=operations,
        clipboard_history=clipboard_history.running,
    )


@router.on("computer.volume")
async def set_volume(context: Context, data: VolumeUpdate) -> None:
    await context.reply("computer.volume.result", volume=await _call(system.set_volume, data.level, muted=data.muted))


@router.on("computer.brightness")
async def set_brightness(context: Context, data: BrightnessUpdate) -> None:
    await context.reply("computer.brightness.result", brightness=await _call(system.set_brightness, data.level))


@router.on("computer.media")
async def media(context: Context, data: MediaCommand) -> None:
    await _call(system.press_media_key, data.action)
    await context.reply("computer.media.result")


@router.on("computer.power")
async def change_power(context: Context, data: PowerCommand) -> None:
    seconds = data.delay_minutes * 60 if data.delay_minutes else None
    await context.reply("computer.power.result", message=await _call(power.power, data.action, seconds))


@router.on("computer.windows")
async def arrange_windows(context: Context, data: WindowCommand) -> None:
    count = (
        await _call(windows.minimize_all)
        if data.action == "minimize_all"
        else len(await _call(windows.tile_windows, []))
    )
    await context.reply("computer.windows.result", count=count)


@router.on("computer.layouts.save")
async def save_layout(context: Context, data: NamedRequest) -> None:
    await _call(desktop_state.save_layout, data.name, await _call(windows.capture_layout))
    await context.reply("computer.layouts.result", layouts=await asyncio.to_thread(desktop_state.list_layouts))


@router.on("computer.layouts.apply")
async def apply_layout(context: Context, data: NamedRequest) -> None:
    moved, missing = await _call(windows.apply_layout, await _call(desktop_state.get_layout, data.name) or [])
    await context.reply("computer.layouts.applied", moved=moved, missing=missing)


@router.on("computer.layouts.delete")
async def delete_layout(context: Context, data: NamedRequest) -> None:
    await _call(desktop_state.delete_layout, data.name)
    await context.reply("computer.layouts.result", layouts=await asyncio.to_thread(desktop_state.list_layouts))


@router.on("computer.files.undo")
async def undo_files(context: Context, data: UndoRequest) -> None:
    message = await _call(changes.undo, data.operation_id)
    operations = await asyncio.to_thread(desktop_state.list_file_operations)
    await context.reply("computer.files.result", message=message, file_operations=operations)


@router.on("computer.clipboard.list")
async def list_clipboard(context: Context, data: ClipboardQuery) -> None:
    await context.reply(
        "computer.clipboard.result", enabled=clipboard_history.running, entries=clipboard_history.entries(data.query)
    )


@router.on("computer.clipboard.copy")
async def copy_clipboard(context: Context, data: ClipboardTarget) -> None:
    await _call(clipboard_history.restore, data.entry_id)
    await context.reply("computer.clipboard.copied", entry_id=data.entry_id)


@router.on("computer.clipboard.clear")
async def clear_clipboard(context: Context, data: Request) -> None:
    clipboard_history.clear()
    await context.reply("computer.clipboard.result", enabled=clipboard_history.running, entries=[])


@router.on("computer.apps.list")
async def list_apps(context: Context, data: Request) -> None:
    await context.reply("computer.apps.result", apps=[app.name for app in await _call(app_catalog.all)])


@router.on("computer.apps.open")
async def open_app(context: Context, data: NamedRequest) -> None:
    await context.reply("computer.apps.opened", name=(await _call(open_installed_app, data.name)).name)


@router.on("computer.health")
async def inspect_health(context: Context, data: HealthRequest) -> None:
    # Measuring folders takes seconds; chat must stay responsive meanwhile.
    manager.spawn(_send_health(context, data.topic))


async def _send_health(context: Context, topic: str) -> None:
    try:
        if topic == "disk":
            report: Any = await asyncio.to_thread(health.disk_report)
        else:
            programs, startup = await asyncio.gather(
                asyncio.to_thread(health.busy_programs), asyncio.to_thread(health.startup_programs)
            )
            report = {"programs": programs, "startup": startup}
    except OSError as exc:
        await context.reply("computer.error", message=str(exc))
        return
    await context.reply("computer.health.result", topic=topic, report=report)
