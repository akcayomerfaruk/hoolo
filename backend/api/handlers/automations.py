"""Creating, changing and starting automations."""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import ValidationError

from api.protocol import Context, Identifier, Request, RequestError, Router
from automations import store
from automations.model import AutomationDraft, explain_validation
from core.bus import bus
from core.messages import msg

router = Router(error_type="automations.error")


class AutomationSave(Request):
    automation: dict[str, Any]
    automation_id: Identifier | None = None


class AutomationTarget(Request):
    automation_id: Identifier


class AutomationToggle(AutomationTarget):
    enabled: bool


async def _apply(function: Any, *args: Any) -> Any:
    try:
        return await asyncio.to_thread(function, *args)
    except LookupError as exc:
        raise RequestError(msg("automation.not_found")) from exc


@router.on("automations.list")
async def list_all(context: Context, data: Request) -> None:
    automations, runs = await asyncio.gather(asyncio.to_thread(store.list_all), asyncio.to_thread(store.list_runs))
    await context.reply("automations.list.result", automations=[item.public() for item in automations], runs=runs)


@router.on("automations.save")
async def save(context: Context, data: AutomationSave) -> None:
    try:
        draft = AutomationDraft.model_validate(data.automation)
    except ValidationError as exc:
        raise RequestError(explain_validation(exc)) from exc
    saved = await _apply(store.save, draft, data.automation_id)
    bus.emit("automations.changed", automation_id=saved.id)
    await context.reply("automations.save.result", automation=saved.public())


@router.on("automations.toggle")
async def toggle(context: Context, data: AutomationToggle) -> None:
    saved = await _apply(store.set_enabled, data.automation_id, data.enabled)
    bus.emit("automations.changed", automation_id=saved.id)
    await context.reply("automations.toggle.result", automation=saved.public())


@router.on("automations.delete")
async def delete(context: Context, data: AutomationTarget) -> None:
    if not await asyncio.to_thread(store.delete, data.automation_id):
        raise RequestError(msg("automation.not_found"))
    bus.emit("automation.cancel", automation_id=data.automation_id)
    bus.emit("automations.changed", automation_id=data.automation_id)
    await context.reply("automations.delete.result", automation_id=data.automation_id)


@router.on("automations.run")
async def run(context: Context, data: AutomationTarget) -> None:
    await _apply(store.get, data.automation_id)
    bus.emit("automation.run", automation_id=data.automation_id)
    await context.reply("automations.run.accepted", automation_id=data.automation_id)


@router.on("automations.cancel")
async def cancel(context: Context, data: AutomationTarget) -> None:
    bus.emit("automation.cancel", automation_id=data.automation_id)
    await context.reply("automations.cancel.accepted", automation_id=data.automation_id)
