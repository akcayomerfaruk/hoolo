"""What the user points at: the word under the mouse with its sentence, and the selected text."""

from __future__ import annotations

import asyncio
import ctypes
import logging
import re
import time
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any

from PIL import ImageGrab

from core.messages import text
from desktop import DesktopError
from desktop.privacy import is_private_window, private_message
from desktop.screen_text import Lines, Word, recognize_words
from desktop.windows import Window, describe_window, front_window, monitor_area

logger = logging.getLogger(__name__)

# Enough around the mouse for the whole sentence, at 100% scaling.
_REACH_X, _REACH_Y = 640, 170
_SELECTION_TIMEOUT = 2.0
_MAX_SELECTION = 2_000
_REMEMBERED_SECONDS = 900
_GA_ROOT = 2
_UIA_TEXT_PATTERN = 10014
_SENTENCE_END = re.compile(r"[.!?…][\"'”’»)\]]*$")
# Programs whose file name does not tell people what they are.
PROGRAM_NAMES = {
    "acrobat": "Acrobat",
    "acrord32": "Acrobat Reader",
    "code": "VS Code",
    "msedge": "Edge",
    "powerpnt": "PowerPoint",
    "winword": "Word",
}
_EDGE = "\"'“”‘’«»„()[]{}<>.,;:!?…*_|/\\•·–—"

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.WindowFromPoint.argtypes = [wintypes.POINT]
_user32.WindowFromPoint.restype = wintypes.HWND
_user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetAncestor.restype = wintypes.HWND
_user32.GetDpiForWindow.argtypes = [wintypes.HWND]


def program_name(process: str) -> str:
    return PROGRAM_NAMES.get(process.casefold(), process[:1].upper() + process[1:])


@dataclass(frozen=True)
class Pointed:
    """What was found; every part may be empty."""

    selection: str = ""
    word: str = ""
    sentence: str = ""
    app: str = ""
    title: str = ""

    @property
    def term(self) -> str:
        return self.selection or self.word

    @property
    def source(self) -> str:
        return " · ".join(part for part in (program_name(self.app), self.title) if part)


# ── Finding the word in the recognised lines ──────────────────────────────


def _distance(word: Word, x: float, y: float) -> float:
    beside = max(word.x - x, 0, x - word.x - word.width)
    above = max(word.y - y, 0, y - word.y - word.height)
    return max(beside, above)


def find_word(lines: Lines, x: float, y: float) -> tuple[int, int] | None:
    """The word at a point, or the nearest one within half a line."""
    best = min(
        (
            (_distance(word, x, y), row, column)
            for row, line in enumerate(lines)
            for column, word in enumerate(line)
            if word.text.strip(_EDGE)
        ),
        default=None,
    )
    if best is None:
        return None
    distance, row, column = best
    return (row, column) if distance <= lines[row][column].height * 0.6 else None


def _bounds(line: list[Word]) -> tuple[float, float, float, float]:
    return (
        min(word.x for word in line),
        min(word.y for word in line),
        max(word.x + word.width for word in line),
        max(word.y + word.height for word in line),
    )


def _same_paragraph(upper: list[Word], lower: list[Word]) -> bool:
    left_a, top_a, right_a, bottom_a = _bounds(upper)
    left_b, top_b, right_b, bottom_b = _bounds(lower)
    height = max(bottom_a - top_a, bottom_b - top_b)
    overlaps = min(right_a, right_b) - max(left_a, left_b) > 0
    similar = min(bottom_a - top_a, bottom_b - top_b) > height * 0.55
    return overlaps and similar and -0.5 * height < top_b - bottom_a < 1.3 * height


def word_with_sentence(lines: Lines, row: int, column: int) -> tuple[str, str]:
    """The word without punctuation, and the sentence it stands in even when that runs over lines."""
    first = last = row
    while first > 0 and _same_paragraph(lines[first - 1], lines[first]):
        first -= 1
    while last < len(lines) - 1 and _same_paragraph(lines[last], lines[last + 1]):
        last += 1

    words: list[str] = []
    position = 0
    joins_next = False
    for index in range(first, last + 1):
        for place, word in enumerate(lines[index]):
            if joins_next and words:
                words[-1] = words[-1][:-1] + word.text
            else:
                words.append(word.text)
            if (index, place) == (row, column):
                position = len(words) - 1
            is_split = place == len(lines[index]) - 1 and index < last and re.search(r"[^\W\d_]-$", word.text)
            joins_next = bool(is_split) and lines[index + 1][0].text[:1].islower()

    start = position
    while start > 0 and not _SENTENCE_END.search(words[start - 1]):
        start -= 1
    end = position
    while end < len(words) - 1 and not _SENTENCE_END.search(words[end]):
        end += 1
    return words[position].strip(_EDGE), " ".join(words[start : end + 1])[:1_000]


# ── Asking Windows ────────────────────────────────────────────────────────


def cursor_position() -> tuple[int, int]:
    point = wintypes.POINT()
    if not _user32.GetCursorPos(ctypes.byref(point)):
        raise DesktopError(text("Farenin yeri okunamadı.", "The position of the mouse could not be read."))
    return point.x, point.y


def window_at(x: int, y: int) -> Window | None:
    handle = _user32.WindowFromPoint(wintypes.POINT(x, y))
    return describe_window(_user32.GetAncestor(handle, _GA_ROOT) or handle) if handle else None


def read_selection(limit: int = _MAX_SELECTION) -> str | None:
    """Ask the focused program for its selected text; the clipboard stays as it is. None in a password field."""
    import comtypes
    from comtypes.client import CreateObject, GetModule

    comtypes.CoInitialize()
    try:
        client: Any = GetModule("UIAutomationCore.dll")
        automation = CreateObject(client.CUIAutomation, interface=client.IUIAutomation)
        element = automation.GetFocusedElement()
        walker = automation.ControlViewWalker
        for _level in range(6):
            if not element:
                return ""
            if element.CurrentIsPassword:
                return None
            pattern = element.GetCurrentPattern(_UIA_TEXT_PATTERN)
            if pattern:
                ranges = pattern.QueryInterface(client.IUIAutomationTextPattern).GetSelection()
                return str(ranges.GetElement(0).GetText(limit)) if ranges.Length else ""
            element = walker.GetParentElement(element)
    except (OSError, ValueError) as exc:  # COM errors are OSErrors; many programs offer no text.
        logger.debug("Seçili metin okunamadı: %s", exc)
    return ""


async def selected_text(read: Callable[[], str | None] = read_selection) -> str:
    """In one line; empty when nothing is selected or the program does not answer in time."""
    try:
        return " ".join((await asyncio.wait_for(asyncio.to_thread(read), _SELECTION_TIMEOUT) or "").split())
    except TimeoutError:
        return ""


async def _read_word(window: Window, x: int, y: int) -> tuple[str, str]:
    scale = (_user32.GetDpiForWindow(window.handle) or 96) / 96
    screen, frame = monitor_area(window.handle), window.box
    box = (
        max(screen.x, frame.x, round(x - _REACH_X * scale)),
        max(screen.y, frame.y, round(y - _REACH_Y * scale)),
        min(screen.x + screen.width, frame.x + frame.width, round(x + _REACH_X * scale)),
        min(screen.y + screen.height, frame.y + frame.height, round(y + _REACH_Y * scale)),
    )
    if box[2] - box[0] < 20 or box[3] - box[1] < 10:
        return "", ""
    picture = await asyncio.to_thread(ImageGrab.grab, bbox=box, all_screens=True)
    lines = await recognize_words(picture)
    found = find_word(lines, x - box[0], y - box[1])
    return word_with_sentence(lines, *found) if found else ("", "")


async def read_pointed(private: str, *, with_word: bool = True) -> Pointed:
    """The selection and the word under the mouse, unless a window is one Hoolo must not look at."""
    front = front_window()
    selection = ""
    if front and not front.is_own:
        if is_private_window(front, private):
            raise DesktopError(private_message(front))
        selection = await selected_text()

    x, y = cursor_position()
    under = window_at(x, y) if with_word else None
    word = sentence = ""
    if under and not under.is_own:
        if is_private_window(under, private):
            raise DesktopError(private_message(under))
        word, sentence = await _read_word(under, x, y)
    window = under if word else front if selection else None
    if window is None:
        return Pointed()
    if selection and sentence and selection.casefold() not in sentence.casefold():
        # Something selected elsewhere; the sentence belongs to the word under the mouse.
        return Pointed(selection, word, sentence, window.process, window.title[:120])
    return Pointed(selection, word, sentence, window.process, window.title[:120])


# ── What was read last ────────────────────────────────────────────────────


class LastPointed:
    """Lets a saved word keep the sentence and page it came from. Only in memory, and only for minutes."""

    def __init__(self) -> None:
        self._pointed = Pointed()
        self._at = 0.0

    def remember(self, pointed: Pointed) -> None:
        self._pointed, self._at = pointed, time.monotonic()

    def about(self, term: str) -> Pointed:
        wanted = term.strip().casefold()
        if not wanted or time.monotonic() - self._at > _REMEMBERED_SECONDS:
            return Pointed()
        known = (self._pointed.word, self._pointed.selection)
        inflected = any(name and _common_start(wanted, name.casefold()) for name in known)
        return self._pointed if inflected or wanted in self._pointed.sentence.casefold() else Pointed()


def _common_start(first: str, second: str) -> bool:
    """ "smile" was saved for "smiled": the same word when most of its letters agree."""
    pairs = zip(first, second, strict=False)
    shared = next((index for index, (a, b) in enumerate(pairs) if a != b), min(len(first), len(second)))
    return shared >= 3 and shared * 3 >= max(len(first), len(second)) * 2


last_pointed = LastPointed()
