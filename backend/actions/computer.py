"""Sound, brightness, media keys, power and windows."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from actions import ToolRisk, tool
from core.messages import text
from desktop import DesktopError, system, windows
from desktop.power import power
from memory import desktop_state


async def _attempt(function: Callable[..., str], *args: Any) -> str:
    try:
        return await asyncio.to_thread(function, *args)
    except (DesktopError, ValueError) as exc:
        return f"Hata: {exc}"


def _volume(action: str, level: int) -> str:
    if action in {"mute", "unmute"}:
        state = system.set_volume(muted=action == "mute")
    elif action == "set":
        state = system.set_volume(level)
    elif action in {"up", "down"}:
        step = level or 10
        state = system.set_volume(change=step if action == "up" else -step)
    else:
        state = system.get_volume()
    return f"Bilgisayar sesi: %{state['level']}{' (sessizde)' if state['muted'] else ''}"


@tool(
    description=("Bilgisayarın ana ses düzeyini okur veya değiştirir. Spotify'ın sesi için spotify_control kullan."),
    parameters={
        "action": {"type": "STRING", "enum": ["get", "set", "up", "down", "mute", "unmute"]},
        "level": {"type": "INTEGER", "description": "set için 0-100; up ve down için adım (varsayılan 10)"},
    },
    risk="open",
)
async def volume_control(action: str = "get", level: int = 0) -> str:
    return await _attempt(_volume, action, int(level))


def _brightness(level: int) -> str:
    return f"Ekran parlaklığı: %{system.set_brightness(level) if level else system.get_brightness()}"


@tool(
    description="Dizüstü ekranının parlaklığını okur veya ayarlar.",
    parameters={"level": {"type": "INTEGER", "description": "5-100; yalnızca okumak için boş bırak"}},
    risk="open",
)
async def brightness_control(level: int = 0) -> str:
    return await _attempt(_brightness, int(level))


def _media(action: str) -> str:
    system.press_media_key(action)
    return "Medya komutu gönderildi."


@tool(
    description=(
        "Klavyedeki medya tuşlarına basar; hangi oynatıcı açıksa onu etkiler. "
        "Belirli bir şarkı veya Spotify istenirse spotify_control kullan."
    ),
    parameters={"action": {"type": "STRING", "enum": ["play_pause", "next", "previous", "stop"]}},
    risk="open",
)
async def media_control(action: str) -> str:
    return await _attempt(_media, action)


def _power_risk(args: dict[str, Any]) -> ToolRisk:
    return "open" if str(args.get("action")) in {"lock", "cancel"} else "write"


def _power_summary(args: dict[str, Any]) -> str:
    action, minutes = str(args.get("action")), float(args.get("delay_minutes") or 1)
    if action == "sleep" and minutes <= 1:
        return text("Bilgisayar uyku moduna alınacak.", "The computer will go to sleep.")
    if action == "restart":
        return text(
            f"Bilgisayar {minutes:g} dakika sonra yeniden başlayacak. Açık işlerini kaydet.",
            f"The computer will restart in {minutes:g} minutes. Save your open work.",
        )
    if action == "sleep":
        return text(
            f"Bilgisayar {minutes:g} dakika sonra uyuyacak.", f"The computer will go to sleep in {minutes:g} minutes."
        )
    return text(
        f"Bilgisayar {minutes:g} dakika sonra kapanacak. Açık işlerini kaydet.",
        f"The computer will shut down in {minutes:g} minutes. Save your open work.",
    )


@tool(
    description=(
        "Bilgisayarı kilitler, uyutur, kapatır veya yeniden başlatır; planlanan kapatmayı iptal eder. "
        "'Bir saat sonra kapat' için delay_minutes=60 kullan. Belirli bir saatte veya tekrar ederek kapatmak için "
        "create_automation kullan."
    ),
    parameters={
        "action": {"type": "STRING", "enum": ["lock", "sleep", "shutdown", "restart", "cancel"]},
        "delay_minutes": {
            "type": "NUMBER",
            "description": "İşlemden önceki süre, en çok 1440; lock için kullanılmaz",
        },
    },
    risk=_power_risk,
    declared_risks=["open", "write"],
    approval_summary=_power_summary,
)
async def power_control(action: str, delay_minutes: float = 0) -> str:
    return await _attempt(power, action, round(float(delay_minutes) * 60) or None)


def _windows(action: str, window: str, placement: str, names: list[str], layout: str) -> str:
    if action == "list":
        found = windows.list_windows()
        return "\n".join(f"- {item.process}: {item.title[:120]}" for item in found) or "Açık pencere yok."
    if action == "focus":
        return f"Öne getirildi: {windows.focus_window(window).title}"
    if action == "place":
        return f"Yerleştirildi: {windows.place_window(window, placement).title}"
    if action == "tile":
        return "Yan yana dizildi: " + ", ".join(item.process for item in windows.tile_windows(names))
    if action == "minimize_all":
        return f"{windows.minimize_all()} pencere küçültüldü."
    if action == "close":
        return f"Kapatma isteği gönderildi: {windows.close_window(window).title}"
    if action == "save_layout":
        captured = windows.capture_layout()
        desktop_state.save_layout(layout, captured)
        return f"'{layout}' düzeni {len(captured)} pencereyle kaydedildi."
    if action == "apply_layout":
        saved = desktop_state.get_layout(layout)
        if saved is None:
            names_text = ", ".join(item["name"] for item in desktop_state.list_layouts()) or "yok"
            return f"Hata: '{layout}' düzeni bulunamadı. Kayıtlı düzenler: {names_text}"
        moved, missing = windows.apply_layout(saved)
        return f"{moved} pencere yerleştirildi." + (f" Açık olmayanlar: {', '.join(missing)}" if missing else "")
    return "Hata: Geçersiz pencere işlemi."


def _windows_risk(args: dict[str, Any]) -> ToolRisk:
    action = str(args.get("action"))
    if action == "list":
        return "screen_capture"  # Titles can reveal private documents to the AI service.
    return "write" if action == "close" else "open"


def _windows_summary(args: dict[str, Any]) -> str:
    if str(args.get("action")) == "close":
        name = str(args.get("window", ""))
        return text(f"'{name}' penceresi kapatılacak.", f"The window '{name}' will be closed.")
    return text("Açık pencerelerin başlıkları okunacak.", "The titles of the open windows will be read.")


@tool(
    description=(
        "Açık pencereleri yönetir: listeler, öne getirir, yaslar, büyütür, küçültür, yan yana dizer, kapatır; "
        "pencere düzenini adıyla kaydedip geri yükler. Pencereyi uygulama adı veya başlığıyla belirt."
    ),
    parameters={
        "action": {
            "type": "STRING",
            "enum": ["list", "focus", "place", "tile", "minimize_all", "close", "save_layout", "apply_layout"],
        },
        "window": {"type": "STRING", "description": "focus, place ve close için uygulama adı veya pencere başlığı"},
        "placement": {"type": "STRING", "enum": list(windows.PLACEMENTS), "description": "place için konum"},
        "names": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "tile için uygulama adları; boşsa öndeki pencereler",
        },
        "layout": {"type": "STRING", "description": "save_layout ve apply_layout için düzen adı"},
    },
    risk=_windows_risk,
    declared_risks=["open", "write", "screen_capture"],
    approval_summary=_windows_summary,
)
async def window_control(
    action: str, window: str = "", placement: str = "maximize", names: list[str] | None = None, layout: str = ""
) -> str:
    return await _attempt(_windows, action, window, placement, names or [], layout)
