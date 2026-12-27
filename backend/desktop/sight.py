"""Pictures of the screen for a live conversation the user has allowed to look."""

from __future__ import annotations

import base64
import ctypes
import io
import threading
from ctypes import wintypes
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageGrab

from desktop.privacy import is_private_window
from desktop.windows import Box, Window, list_windows, monitor_area

_MAX_SIDE = 1440
_THUMBNAIL = (48, 27)
# Below this a blinking cursor or a clock would count as news.
_CHANGED_BY = 10
_BORDER = 9

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetForegroundWindow.restype = wintypes.HWND
_shell32 = ctypes.WinDLL("shell32")

_BUSY, _FULL_SCREEN_GAME, _PRESENTATION = 2, 3, 4


@dataclass(frozen=True)
class Frame:
    jpeg: bytes
    hidden: tuple[str, ...]

    def public(self) -> dict[str, object]:
        return {"data": base64.b64encode(self.jpeg).decode(), "hidden": list(self.hidden)}


def cover(picture: Image.Image, screen: Box, windows: list[Window], private: str) -> tuple[str, ...]:
    """Paint over what is visible of the windows Hoolo must not see. The front window comes first in the list."""
    mask = Image.new("1", picture.size)
    draw = ImageDraw.Draw(mask)
    hidden = []
    for window in reversed(windows):
        if window.minimized:
            continue
        secret = is_private_window(window, private)
        if not secret and (window.is_own or window.see_through):
            continue  # It does not really cover what lies below.
        # Windows counts an invisible border of a few pixels as part of a window.
        margin = 0 if secret else _BORDER
        left, top = window.box.x - screen.x + margin, window.box.y - screen.y + margin
        right, bottom = left + window.box.width - 2 * margin, top + window.box.height - 2 * margin
        if right <= max(left, 0) or bottom <= max(top, 0) or left >= screen.width or top >= screen.height:
            continue
        draw.rectangle((left, top, right, bottom), fill=int(secret))
        if secret:
            hidden.append(window.process)
    picture.paste("black", mask=mask)
    return tuple(dict.fromkeys(hidden)) if mask.getbbox() else ()


class Sight:
    """Takes a picture only when the screen shows something new."""

    def __init__(self) -> None:
        self._last: Image.Image | None = None
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._last = None

    def is_new(self, picture: Image.Image) -> bool:
        small = picture.convert("L").resize(_THUMBNAIL, Image.Resampling.BOX)
        with self._lock:
            previous, self._last = self._last, small
            if previous is None:
                return True
            if max(ImageChops.difference(previous, small).tobytes()) >= _CHANGED_BY:
                return True
            self._last = previous  # Slow changes add up until they are worth a picture.
            return False

    def look(self, private: str) -> Frame | None:
        """The monitor with the front window, or None while nothing has changed."""
        screen = monitor_area(_user32.GetForegroundWindow() or 0)
        # Listed twice: a window may open or move while the picture is taken.
        before = list_windows()
        picture = ImageGrab.grab(
            bbox=(screen.x, screen.y, screen.x + screen.width, screen.y + screen.height), all_screens=True
        ).convert("RGB")
        hidden = cover(picture, screen, before, private) + cover(picture, screen, list_windows(), private)
        if not self.is_new(picture):
            return None
        picture.thumbnail((_MAX_SIDE, _MAX_SIDE), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        picture.save(buffer, format="JPEG", quality=70)
        return Frame(buffer.getvalue(), tuple(dict.fromkeys(hidden)))


def is_full_screen() -> bool:
    """Whether a film, a game or a presentation fills the screen."""
    state = ctypes.c_int()
    if _shell32.SHQueryUserNotificationState(ctypes.byref(state)):
        return False
    return state.value in {_BUSY, _FULL_SCREEN_GAME, _PRESENTATION}


sight = Sight()
