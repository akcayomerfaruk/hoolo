"""Lets the AI do a task in an open program by looking, clicking and typing. Off until the user turns it on."""

from __future__ import annotations

import asyncio
from typing import Any

from actions import tool
from config.settings import Settings
from core import screen_rules as rules
from core.messages import text
from core.screen_control import screen_control
from desktop import DesktopError
from desktop.privacy import is_private_window, private_message
from desktop.windows import Window, find_window, list_windows


def _target(program: str) -> Window:
    windows = [window for window in list_windows() if not window.is_own]
    if not program.strip():
        windows = [window for window in windows if not window.minimized]
    return find_window(program, windows)


def _summary(args: dict[str, Any]) -> str:
    goal = str(args.get("task") or "")[:400]
    try:
        name = _target(str(args.get("program") or "")).process
    except DesktopError:
        name = str(args.get("program") or "?")
    return text(
        f"Hoolo, {name} programında senin yerine tıklayıp yazacak: {goal}\n\nBu sırada pencerenin görüntüsü her adımda "
        "Gemini'ye gönderilir. Durdurmak için Esc'e bas ya da fareyi oynat.",
        f"Hoolo will click and type for you in {name}: {goal}\n\nA picture of the window goes to Gemini at every step. "
        "Press Esc or move the mouse to stop.",
    )


@tool(
    description=(
        "Açık bir programın penceresinde kullanıcının yerine tıklayıp yazarak bir işi yapar. Yalnızca başka hiçbir "
        "araç işi yapamıyorsa ve kullanıcı bunu istediyse kullan. Program açık değilse önce onu aç. İş arka planda "
        "sürer, sonucu kullanıcıya ayrıca bildirilir. Ödeme, parola, doğrulama kodu ve CAPTCHA için kullanılamaz."
    ),
    parameters={
        "task": {"type": "STRING", "description": "Yapılacak iş, tüm ayrıntılarıyla ve kullanıcının dilinde"},
        "program": {"type": "STRING", "description": "Programın veya pencerenin adı; boşsa öndeki pencere"},
    },
    requires_config=["gemini_api_key", "screen_control_enabled"],
    risk="screen_capture",
    approval_summary=_summary,
)
async def use_computer(task: str = "", program: str = "") -> str:
    task = " ".join(task.split())
    if not task or len(task) > 1000:
        return "Hata: task 1-1000 karakter olmalı."
    if rules.is_paying(task) or rules.needs_the_user(task):
        return "Hata: Ödeme, satın alma, kart bilgisi ve doğrulama adımlarını kullanıcının kendisi yapmalı."
    settings = Settings.load()
    try:
        window = await asyncio.to_thread(_target, program)
        if is_private_window(window, settings.private_apps):
            return f"Hata: {private_message(window)}"
        if window.runs_commands:
            return "Hata: Komut pencerelerinde çalışılmaz."
        control = screen_control.start(task, window, settings.private_apps)
    except (DesktopError, ValueError) as exc:
        return f"Hata: {exc}"
    return (
        f"{control.program} penceresinde başlandı. Henüz bitmedi; bittiğinde sonuç kullanıcıya bildirilecek. "
        "Kullanıcı Esc ile durdurabilir."
    )
