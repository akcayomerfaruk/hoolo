"""Lets the assistant prepare automations; saving always needs the user's approval."""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import ValidationError

from actions import ToolRisk, tool
from automations import store
from automations.model import AutomationDraft, describe, describe_trigger, explain_validation
from core.bus import bus
from core.messages import text

_TRIGGER = {
    "type": "OBJECT",
    "description": (
        "Ne zaman çalışacağı. schedule: time ('09:00') ve days (0=Pazartesi … 6=Pazar). once: at (yerel zaman, "
        "'2026-08-09T14:00'). interval: minutes (en az 5). battery: below (yüzde). app: name (bu uygulama açılınca). "
        "folder: path (bu klasöre dosya gelince), extensions. startup: Hoolo açılınca. "
        "alarm: Hoolo alarmı kapatılınca. manual: yalnızca elle."
    ),
    "properties": {
        "kind": {
            "type": "STRING",
            "enum": ["schedule", "once", "interval", "startup", "battery", "app", "folder", "alarm", "manual"],
        },
        "time": {"type": "STRING"},
        "days": {"type": "ARRAY", "items": {"type": "INTEGER"}},
        "at": {"type": "STRING"},
        "minutes": {"type": "INTEGER"},
        "below": {"type": "INTEGER"},
        "name": {"type": "STRING"},
        "path": {"type": "STRING"},
        "extensions": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": ["kind"],
}
_STEPS = {
    "type": "ARRAY",
    "description": (
        "Sırayla yapılacaklar. open_app: name. open_url: url. say veya notify: text. volume ve brightness: level. "
        "media: action (play_pause, next, previous, stop). layout: name (kayıtlı pencere düzeni). windows: action "
        "(tile, minimize_all). tidy: folder, by (type, month). power: action (lock, sleep, shutdown, restart). "
        "briefing: items (greeting, time, weather, calendar, gmail, todos, news). ask: prompt (o an Hoolo'ya sorulur). "
        "wait: seconds."
    ),
    "items": {
        "type": "OBJECT",
        "properties": {
            "kind": {
                "type": "STRING",
                "enum": [
                    "open_app", "open_url", "say", "notify", "volume", "brightness", "media",
                    "layout", "windows", "tidy", "power", "briefing", "ask", "wait",
                ],
            },
            "name": {"type": "STRING"},
            "url": {"type": "STRING"},
            "text": {"type": "STRING"},
            "level": {"type": "INTEGER"},
            "action": {"type": "STRING"},
            "folder": {"type": "STRING"},
            "by": {"type": "STRING"},
            "items": {"type": "ARRAY", "items": {"type": "STRING"}},
            "prompt": {"type": "STRING"},
            "seconds": {"type": "INTEGER"},
        },
        "required": ["kind"],
    },
}  # fmt: skip


def _draft(args: dict[str, Any]) -> AutomationDraft:
    return AutomationDraft.model_validate(
        {"title": args.get("title", ""), "trigger": args.get("trigger"), "steps": args.get("steps")}
    )


def _creation_summary(args: dict[str, Any]) -> str:
    try:
        return describe(_draft(args))
    except ValidationError as exc:
        return explain_validation(exc)


@tool(
    description=(
        "Zamanlı, tekrarlayan veya bir olaya bağlı otomasyon kurar (örn. 'hafta içi 09:00'da Outlook'u aç', "
        "'her gece 23:30'da bilgisayarı kapat', 'çalışma modu'). Bilgiler eksikse önce sor. Alarm için bunu değil, "
        "Windows Saat aracını kullan."
    ),
    parameters={
        "title": {"type": "STRING", "description": "Kısa ad"},
        "trigger": _TRIGGER,
        "steps": _STEPS,
    },
    risk="write",
    approval_summary=_creation_summary,
)
async def create_automation(title: str, trigger: dict[str, Any], steps: list[dict[str, Any]]) -> str:
    try:
        draft = _draft({"title": title, "trigger": trigger, "steps": steps})
        saved = await asyncio.to_thread(store.save, draft)
    except ValidationError as exc:
        return f"Hata: {explain_validation(exc)}"
    except ValueError as exc:
        return f"Hata: {exc}"
    bus.emit("automations.changed", automation_id=saved.id)
    return f"Otomasyon kuruldu:\n{describe(saved.draft)}\nHoolo açıkken çalışır."


def _management_risk(args: dict[str, Any]) -> ToolRisk:
    action = str(args.get("action", "list"))
    if action == "list":
        return "read"
    return "delete" if action == "delete" else "write"


def _management_summary(args: dict[str, Any]) -> str:
    name = str(args.get("name", ""))
    summaries = {
        "run": (f"'{name}' otomasyonu şimdi çalıştırılacak.", f"Run the automation '{name}' now."),
        "enable": (f"'{name}' otomasyonu açılacak.", f"Turn on the automation '{name}'."),
        "disable": (f"'{name}' otomasyonu kapatılacak.", f"Turn off the automation '{name}'."),
        "delete": (f"'{name}' otomasyonu silinecek.", f"Delete the automation '{name}'."),
    }
    return text(*summaries.get(str(args.get("action")), (name, name)))


@tool(
    description="Kurulu otomasyonları listeler, çalıştırır, açar, kapatır veya siler.",
    parameters={
        "action": {"type": "STRING", "enum": ["list", "run", "enable", "disable", "delete"]},
        "name": {"type": "STRING", "description": "Otomasyonun adı"},
    },
    risk=_management_risk,
    declared_risks=["read", "write", "delete"],
    approval_summary=_management_summary,
)
async def manage_automations(action: str = "list", name: str = "") -> str:
    if action == "list":
        automations = await asyncio.to_thread(store.list_all)
        lines = [
            f"- {item.draft.title} ({'açık' if item.draft.enabled else 'kapalı'}): "
            f"{describe_trigger(item.draft.trigger)}"
            for item in automations
        ]
        return "\n".join(lines) or "Kurulu otomasyon yok."
    try:
        automation = await asyncio.to_thread(store.find, name)
        if action == "run":
            bus.emit("automation.run", automation_id=automation.id)
            return f"'{automation.draft.title}' başlatıldı."
        if action in {"enable", "disable"}:
            await asyncio.to_thread(store.set_enabled, automation.id, action == "enable")
        elif action == "delete":
            await asyncio.to_thread(store.delete, automation.id)
        else:
            return "Hata: Geçersiz işlem."
    except LookupError:
        return f"Hata: '{name}' adlı bir otomasyon bulunamadı."
    except ValueError as exc:
        return f"Hata: {exc}"
    bus.emit("automations.changed", automation_id=automation.id)
    return f"'{automation.draft.title}' güncellendi."
