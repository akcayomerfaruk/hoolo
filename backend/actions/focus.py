"""Lets the user start and stop a focus time by asking for it."""

from __future__ import annotations

import datetime as dt

from actions import tool
from core.focus import focus_timer as timer


@tool(
    description=(
        "Odak süresi (Pomodoro) başlatır, bitirir veya ne kadar kaldığını söyler. Sürerken Hoolo'nun bildirimleri "
        "bekletilir; alarmlar yine çalar."
    ),
    parameters={
        "action": {"type": "STRING", "enum": ["start", "stop", "status"]},
        "minutes": {"type": "INTEGER", "description": "Odak süresi, dakika (varsayılan 25)"},
        "break_minutes": {"type": "INTEGER", "description": "Mola süresi, dakika (varsayılan 5)"},
        "rounds": {"type": "INTEGER", "description": "Kaç odak turu (varsayılan 1)"},
        "goal": {"type": "STRING", "description": "Kullanıcının ne üzerinde çalışacağı (isteğe bağlı)"},
    },
    risk="open",
)
async def focus_mode(
    action: str = "start", minutes: int = 25, break_minutes: int = 5, rounds: int = 1, goal: str = ""
) -> str:
    if action == "stop":
        was_running = timer.focus.phase != "idle"
        timer.stop()
        return "Odak süresi bitirildi." if was_running else "Süren bir odak süresi yok."
    if action == "status":
        focus = timer.focus
        if focus.phase == "idle" or not focus.ends_at:
            return "Süren bir odak süresi yok."
        left = dt.datetime.fromisoformat(focus.ends_at) - dt.datetime.now(dt.UTC)
        name = "Odak" if focus.phase == "focus" else "Mola"
        return f"{name}: {max(1, round(left.total_seconds() / 60))} dakika kaldı ({focus.round}/{focus.rounds}. tur)."
    if action != "start":
        return "Hata: action start, stop veya status olmalı."
    try:
        focus = timer.start(int(minutes), int(break_minutes), int(rounds), goal)
    except ValueError as exc:
        return f"Hata: {exc}"
    return f"{focus.minutes} dakikalık odak süresi başladı ({focus.rounds} tur). Bildirimler molaya kadar bekletilecek."
