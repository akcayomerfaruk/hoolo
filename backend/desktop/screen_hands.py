"""Eyes and hands in one program: a picture of its window, what is under a point, and careful input."""

from __future__ import annotations

import asyncio
import io
import logging
import math
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageGrab

from core.messages import text
from desktop import DesktopError, input_devices
from desktop.pointer import cursor_position, window_at
from desktop.privacy import is_private_window, private_message
from desktop.screen_text import Lines, plain, recognize_words
from desktop.sight import cover
from desktop.windows import Box, Window, bring_to_front, describe_window, front_window, list_windows, monitor_area

logger = logging.getLogger(__name__)

_MAX_SIDE = 1440
_ELEMENT_TIMEOUT = 2.0
_UIA_VALUE_PATTERN = 10002
_EDIT, _DOCUMENT, _COMBO_BOX = 50004, 50030, 50003
# A hand resting on the mouse moves it by a few pixels.
_MOUSE_TOLERANCE = 12


@dataclass(frozen=True)
class Element:
    """A control as its program describes it; all empty when the program does not say."""

    name: str = ""
    editable: bool = False
    password: bool = False


@dataclass(frozen=True)
class View:
    window: Window
    box: Box
    jpeg: bytes = b""
    lines: Lines = field(default_factory=list)

    @property
    def text(self) -> str:
        return f"{self.window.title}\n{plain(self.lines)}"

    def point(self, x: int, y: int) -> tuple[int, int]:
        """From thousandths of the picture to the screen."""
        width, height = self.box.width - 1, self.box.height - 1
        return self.box.x + round(x * width / 1000), self.box.y + round(y * height / 1000)

    def label(self, x: int, y: int) -> str:
        """The words written at a point of the screen or right beside it."""
        at_x, at_y = x - self.box.x, y - self.box.y
        for line in self.lines:
            near = [
                word
                for word in line
                if word.y - word.height / 2 <= at_y <= word.y + word.height * 1.5
                and word.x - 4 * word.height <= at_x <= word.x + word.width + 4 * word.height
            ]
            if near:
                return " ".join(word.text for word in near)
        return ""


def visible_box(window: Window) -> Box:
    screen, frame = monitor_area(window.handle), window.box
    left, top = max(screen.x, frame.x), max(screen.y, frame.y)
    right = min(screen.x + screen.width, frame.x + frame.width)
    bottom = min(screen.y + screen.height, frame.y + frame.height)
    if right - left < 40 or bottom - top < 40:
        raise DesktopError(text("Pencere ekranda görünmüyor.", "The window is not visible on the screen."))
    return Box(left, top, right - left, bottom - top)


def read_element(at: tuple[int, int] | None) -> Element:
    """The control at a point, or the one that receives the keys."""
    import comtypes
    from comtypes.client import CreateObject, GetModule

    comtypes.CoInitialize()
    try:
        client: Any = GetModule("UIAutomationCore.dll")
        automation = CreateObject(client.CUIAutomation, interface=client.IUIAutomation)
        found = automation.ElementFromPoint(client.tagPOINT(*at)) if at else automation.GetFocusedElement()
        if not found:
            return Element()
        kind = found.CurrentControlType
        editable = kind in {_EDIT, _COMBO_BOX, _DOCUMENT} and bool(found.CurrentIsEnabled)
        value = found.GetCurrentPattern(_UIA_VALUE_PATTERN) if editable else None
        if value and value.QueryInterface(client.IUIAutomationValuePattern).CurrentIsReadOnly:
            editable = False  # The page of a browser is a document too.
        return Element(str(found.CurrentName or "")[:200], editable, bool(found.CurrentIsPassword))
    except (OSError, ValueError, AttributeError) as exc:  # COM errors are OSErrors.
        logger.debug("Denetim okunamadı: %s", exc)
        return Element()


class ScreenHands:
    """Only ever works in the programs the user has agreed to."""

    def __init__(self, window: Window, private: str) -> None:
        self._window = window
        self._private = private
        self._programs = {window.process.casefold()}
        self._mouse = (0, 0)
        self._input = 0
        self._escaped = False

    # ── The user comes first ───────────────────────────────────────────────

    def watch(self) -> None:
        """From now on every movement and key is the user's."""
        self._escaped = input_devices.was_pressed("escape")
        self._mouse, self._input = cursor_position(), input_devices.last_input()

    def user_is_back(self) -> bool:
        if self._escaped or input_devices.was_pressed("escape"):
            return True
        mouse, latest = cursor_position(), input_devices.last_input()
        if math.dist(mouse, self._mouse) > _MOUSE_TOLERANCE:
            return True
        # Something was pressed, and it was not just the mouse trembling.
        if latest != self._input and mouse == self._mouse:
            return True
        self._input = latest
        return False

    # ── Looking ────────────────────────────────────────────────────────────

    def begin(self) -> None:
        bring_to_front(self._window)

    def allow(self, window: Window) -> None:
        self._programs.add(window.process.casefold())

    def is_allowed(self, window: Window) -> bool:
        return window.process.casefold() in self._programs

    def front(self) -> Window:
        """The window to work in. Hoolo's own windows step back."""
        window = front_window()
        if window is None or window.is_own:
            current = describe_window(self._window.handle)
            if current is None:
                raise DesktopError(text("Kullandığım pencere kapandı.", "The window I was using has been closed."))
            window = bring_to_front(current)
        if is_private_window(window, self._private):
            raise DesktopError(private_message(window))
        if self.is_allowed(window):
            self._window = window
        return window

    async def look(self, window: Window) -> View:
        picture, box = await asyncio.to_thread(self._photograph, window)
        lines = await recognize_words(picture)
        picture.thumbnail((_MAX_SIDE, _MAX_SIDE), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        picture.save(buffer, format="JPEG", quality=75)
        return View(window, box, buffer.getvalue(), lines)

    def _photograph(self, window: Window) -> tuple[Image.Image, Box]:
        box = visible_box(window)
        # Listed twice: a window may open or move while the picture is taken.
        before = list_windows()
        picture = ImageGrab.grab(bbox=(box.x, box.y, box.x + box.width, box.y + box.height), all_screens=True).convert(
            "RGB"
        )
        cover(picture, box, before, self._private)
        cover(picture, box, list_windows(), self._private)
        return picture, box

    def window_at(self, x: int, y: int) -> Window | None:
        return window_at(x, y)

    async def element(self, at: tuple[int, int] | None = None) -> Element:
        try:
            return await asyncio.wait_for(asyncio.to_thread(read_element, at), _ELEMENT_TIMEOUT)
        except TimeoutError:
            return Element()

    # ── Acting ─────────────────────────────────────────────────────────────

    async def act(self, kind: str, *, at: tuple[int, int] = (0, 0), written: str = "", steps: int = 0) -> None:
        await asyncio.to_thread(self._act, kind, at, written, steps)
        escaped = self._escaped
        self.watch()
        self._escaped = self._escaped or escaped

    def _act(self, kind: str, at: tuple[int, int], written: str, steps: int) -> None:
        if kind == "type":
            input_devices.type_text(written)
        elif kind == "press":
            input_devices.press(written)
        elif kind == "scroll":
            input_devices.scroll(*at, steps)
        else:
            button = "right" if kind == "right_click" else "left"
            input_devices.click(*at, button=button, times=2 if kind == "double_click" else 1)
