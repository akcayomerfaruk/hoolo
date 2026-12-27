"""Lock, sleep, shut down and restart, after a countdown the user can stop.

Windows' own countdown closes every program by force, unsaved work included. Hoolo counts
itself and then asks Windows for an ordinary shutdown, which waits for unsaved documents.
"""

from __future__ import annotations

import ctypes
import logging
import threading
from ctypes import wintypes
from typing import Literal

from core.bus import bus
from core.messages import text
from desktop import DesktopError
from desktop.system import run_hidden

logger = logging.getLogger(__name__)

PowerAction = Literal["lock", "sleep", "shutdown", "restart", "cancel"]
WARNING_SECONDS = 60
MAX_DELAY_SECONDS = 24 * 3600

_lock = threading.Lock()
_timers: list[threading.Timer] = []


def _sleep() -> None:
    off = wintypes.BOOLEAN(0)
    if not ctypes.WinDLL("powrprof").SetSuspendState(off, off, off):
        raise DesktopError(text("Bilgisayar uyku moduna alınamadı.", "The computer could not be put to sleep."))


def _carry_out(action: str) -> None:
    if action == "sleep":
        _sleep()
    elif run_hidden(["shutdown.exe", "/s" if action == "shutdown" else "/r", "/t", "0"]).returncode != 0:
        raise DesktopError(text("Windows kapatmayı başlatamadı.", "Windows could not start the shutdown."))


def _finish(action: str) -> None:
    _forget_timers()
    try:
        _carry_out(action)
    except DesktopError as exc:
        logger.warning("Güç işlemi tamamlanamadı: %s", exc)
        bus.emit("computer.power.failed", action=action, message=str(exc))


def _forget_timers() -> bool:
    with _lock:
        waiting = [timer for timer in _timers if timer.is_alive()]
        for timer in _timers:
            timer.cancel()
        _timers.clear()
    return bool(waiting)


def _what_happens(action: str, seconds: int) -> str:
    when_tr = f"{seconds} saniye" if seconds < 120 else f"{round(seconds / 60)} dakika"
    when_en = f"{seconds} seconds" if seconds < 120 else f"{round(seconds / 60)} minutes"
    verb_tr = {"sleep": "uyuyacak", "shutdown": "kapanacak", "restart": "yeniden başlayacak"}[action]
    verb_en = {"sleep": "go to sleep", "shutdown": "shut down", "restart": "restart"}[action]
    return text(f"Bilgisayar {when_tr} sonra {verb_tr}.", f"The computer will {verb_en} in {when_en}.")


def _warn(action: str, seconds: int) -> None:
    bus.emit("computer.power.pending", action=action, seconds=seconds, message=_what_happens(action, seconds))


def _start_timer(seconds: float, function: object, *args: object) -> None:
    timer = threading.Timer(seconds, function, args)  # type: ignore[arg-type]
    timer.daemon = True
    with _lock:
        _timers.append(timer)
    timer.start()


def power(action: str, delay_seconds: int | None = None) -> str:
    """Locking is immediate, sleep unless a delay is given; turning off always counts down."""
    if action == "lock":
        if not ctypes.WinDLL("user32").LockWorkStation():
            raise DesktopError(text("Bilgisayar kilitlenemedi.", "The computer could not be locked."))
        return text("Bilgisayar kilitlendi.", "The computer is locked.")
    if action == "cancel":
        if _forget_timers():
            bus.emit("computer.power.cancelled")
            return text("Vazgeçildi, bilgisayar açık kalacak.", "Cancelled, the computer stays on.")
        return text("Bekleyen bir kapatma yoktu.", "Nothing was about to happen.")
    if action not in {"sleep", "shutdown", "restart"}:
        raise DesktopError(text("Geçersiz güç işlemi.", "Unknown power action."))
    if action == "sleep" and not delay_seconds:
        _forget_timers()
        _sleep()
        return text("Bilgisayar uyku moduna alındı.", "The computer went to sleep.")

    delay = max(30, min(int(delay_seconds or WARNING_SECONDS), MAX_DELAY_SECONDS))
    _forget_timers()
    _start_timer(delay, _finish, action)
    if delay > WARNING_SECONDS:
        _start_timer(delay - WARNING_SECONDS, _warn, action, WARNING_SECONDS)
    else:
        _warn(action, delay)
    note = text(" Hoolo açık kalmalı.", " Hoolo has to stay open.") if delay > WARNING_SECONDS else ""
    return _what_happens(action, delay) + note
