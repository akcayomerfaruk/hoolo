"""Key presses and mouse clicks on behalf of the user. Every one of them goes through this module."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

from core.messages import text
from desktop import DesktopError

_INPUT_MOUSE, _INPUT_KEYBOARD = 0, 1
_KEY_EXTENDED, _KEY_UP, _KEY_UNICODE = 0x1, 0x2, 0x4
_WHEEL, _WHEEL_STEP = 0x0800, 120
_BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010)}

MODIFIERS = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12}
KEYS = {
    **MODIFIERS,
    "enter": 0x0D,
    "tab": 0x09,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "insert": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    **{letter: ord(letter.upper()) for letter in "abcdefghijklmnopqrstuvwxyz0123456789"},
    **{f"f{number}": 0x6F + number for number in range(1, 13)},
}
_EXTENDED = {"delete", "insert", "home", "end", "pageup", "pagedown", "left", "up", "right", "down"}
_HELD_BY_PEOPLE = (*MODIFIERS.values(), 0x5B, 0x5C)  # and the two Windows keys

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetAsyncKeyState.restype = ctypes.c_short


class _Mouse(ctypes.Structure):
    _fields_ = (
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("data", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("extra", ctypes.c_size_t),
    )


class _Keyboard(ctypes.Structure):
    _fields_ = (
        ("key", wintypes.WORD),
        ("scan", wintypes.WORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("extra", ctypes.c_size_t),
    )


class _Details(ctypes.Union):
    _fields_ = (("mouse", _Mouse), ("keyboard", _Keyboard))


class Input(ctypes.Structure):
    _fields_ = (("kind", wintypes.DWORD), ("details", _Details))


def _send(inputs: list[Input]) -> None:
    """Windows refuses when a program with more rights is in front."""
    batch = (Input * len(inputs))(*inputs)
    if _user32.SendInput(len(inputs), batch, ctypes.sizeof(Input)) != len(inputs):
        raise DesktopError(
            text("Windows bu pencereye tuş göndermeye izin vermedi.", "Windows did not allow keys for this window.")
        )


def _set_cursor(x: int, y: int) -> None:
    if not _user32.SetCursorPos(x, y):
        raise DesktopError(text("Fare oynatılamadı.", "The mouse could not be moved."))


def _key(name: str, *, up: bool = False) -> Input:
    flags = (_KEY_EXTENDED if name in _EXTENDED else 0) | (_KEY_UP if up else 0)
    return Input(_INPUT_KEYBOARD, _Details(keyboard=_Keyboard(KEYS[name], 0, flags, 0, 0)))


def _mouse(flags: int, data: int = 0) -> Input:
    return Input(_INPUT_MOUSE, _Details(mouse=_Mouse(0, 0, data & 0xFFFFFFFF, flags, 0, 0)))


def parse_keys(shortcut: str) -> list[str]:
    """ "Ctrl + A" as names from `KEYS`: modifiers first and exactly one other key."""
    names = [part.strip().casefold() for part in shortcut.split("+")]
    *held, last = names
    if last not in KEYS or last in MODIFIERS or any(name not in MODIFIERS for name in held):
        raise DesktopError(text(f"Bilinmeyen tuş: {shortcut}", f"Unknown key: {shortcut}"))
    return names


def press(shortcut: str) -> None:
    names = parse_keys(shortcut)
    _send([*(_key(name) for name in names), *(_key(name, up=True) for name in reversed(names))])


def type_text(content: str) -> None:
    """Letters as such, so the keyboard layout does not matter. Line breaks become spaces: Enter often sends."""
    units = " ".join(content.splitlines()).encode("utf-16-le")
    inputs = [
        Input(
            _INPUT_KEYBOARD, _Details(keyboard=_Keyboard(0, int.from_bytes(units[at : at + 2], "little"), flags, 0, 0))
        )
        for at in range(0, len(units), 2)
        for flags in (_KEY_UNICODE, _KEY_UNICODE | _KEY_UP)
    ]
    # Small portions: some programs lose keys that arrive all at once.
    for start in range(0, len(inputs), 40):
        _send(inputs[start : start + 40])
        time.sleep(0.01)


def click(x: int, y: int, *, button: str = "left", times: int = 1) -> None:
    down, up = _BUTTONS[button]
    _set_cursor(x, y)
    time.sleep(0.05)
    for _ in range(times):
        _send([_mouse(down), _mouse(up)])


def scroll(x: int, y: int, steps: int) -> None:
    """Up for positive steps."""
    _set_cursor(x, y)
    time.sleep(0.05)
    for _ in range(abs(steps)):
        _send([_mouse(_WHEEL, _WHEEL_STEP if steps > 0 else -_WHEEL_STEP)])


class _LastInput(ctypes.Structure):
    _fields_ = (("size", wintypes.UINT), ("time", wintypes.DWORD))


def last_input() -> int:
    """When a key, button or movement last arrived, in the clock of Windows."""
    found = _LastInput(size=ctypes.sizeof(_LastInput))
    _user32.GetLastInputInfo(ctypes.byref(found))
    return int(found.time)


def was_pressed(name: str) -> bool:
    """Down now, or tapped since the last time this was asked."""
    return bool(_user32.GetAsyncKeyState(KEYS[name]) & 0x8001)


def is_down(key: int) -> bool:
    return bool(_user32.GetAsyncKeyState(key) & 0x8000)


def wait_for_release(timeout: float = 1.5) -> bool:
    """Ctrl or Shift still held from a shortcut would turn the next key into another command."""
    deadline = time.monotonic() + timeout
    while any(is_down(key) for key in _HELD_BY_PEOPLE):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True
