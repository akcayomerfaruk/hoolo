"""Takes the selected text out of any program and writes another one in its place."""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass

from core.messages import text
from desktop import DesktopError, clipboard, input_devices
from desktop.pointer import program_name, read_selection
from desktop.privacy import is_private_window, private_message
from desktop.windows import Window, bring_to_front, describe_window, front_window

MAX_LENGTH = 12_000
_READ_TIMEOUT = 2.0
# A slow program must have read the clipboard before it gets its old content back.
_PASTE_SECONDS = 0.8


@dataclass(frozen=True)
class Selection:
    id: str
    text: str
    handle: int
    pid: int
    source: str
    writable: bool


def _copy() -> str:
    """For programs that only answer to the copy command. The clipboard gets its content back."""
    if clipboard.is_private() or not input_devices.wait_for_release():
        return ""
    before = clipboard.snapshot()
    if before is None:
        return ""
    number = clipboard.change_number()
    # Not Ctrl+C: in a terminal without a selection that ends the running program.
    input_devices.press("ctrl+insert")
    deadline = time.monotonic() + 0.6
    while clipboard.change_number() == number:
        if time.monotonic() > deadline:
            return ""
        time.sleep(0.02)
    try:
        return "" if clipboard.is_private() else clipboard.read_text(MAX_LENGTH + 1)
    finally:
        clipboard.restore(before)


async def take_selection(private: str) -> Selection | None:
    """The selected text of the program in front; None when nothing is selected."""
    window = await asyncio.to_thread(front_window)
    if window is None or window.is_own:
        return None
    if is_private_window(window, private):
        raise DesktopError(private_message(window))
    try:
        found = await asyncio.wait_for(asyncio.to_thread(read_selection, MAX_LENGTH + 1), _READ_TIMEOUT)
    except TimeoutError:
        found = ""
    if found == "":
        found = await asyncio.to_thread(_copy)
    content = (found or "").replace("\r\n", "\n").replace("\r", "\n")
    if not content.strip():
        return None
    if len(content) > MAX_LENGTH:
        raise DesktopError(
            text(
                f"Seçili yazı çok uzun. En fazla {MAX_LENGTH} karakter seç.",
                f"The selected text is too long. Select up to {MAX_LENGTH} characters.",
            )
        )
    source = " · ".join(part for part in (program_name(window.process), window.title[:120]) if part)
    return Selection(uuid.uuid4().hex, content, window.handle, window.pid, source, not window.runs_commands)


def _with_edges(original: str, replacement: str) -> str:
    """The empty lines around the selection stay, or paragraphs would run together."""
    start = original[: len(original) - len(original.lstrip())]
    end = original[len(original.rstrip()) :]
    return start + replacement.strip() + end


def _return_to(selection: Selection) -> Window | None:
    window = describe_window(selection.handle)
    if window is None or window.pid != selection.pid:
        return None
    bring_to_front(window)
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline:
        front = front_window()
        if front and front.handle == selection.handle:
            return front
        time.sleep(0.03)
    return None


def replace_selection(selection: Selection, replacement: str) -> None:
    """Write over the selection where it was. If that is not possible, the text waits on the clipboard."""
    if not selection.writable:
        raise DesktopError(
            text(
                "Terminale yazmıyorum: yazılan satırlar komut olarak çalışabilir. Kopyalayıp kendin yapıştırabilirsin.",
                "I do not write into a terminal: lines there can run as commands. Copy it and paste it yourself.",
            )
        )
    content = _with_edges(selection.text, replacement)
    if _return_to(selection) is None or not input_devices.wait_for_release():
        clipboard.write_text(content)
        raise DesktopError(
            text(
                "O pencereye dönülemedi. Yazı panoda: istediğin yere Ctrl+V ile yapıştır.",
                "Could not go back to that window. The text is on the clipboard: paste it with Ctrl+V.",
            )
        )
    before = None if clipboard.is_private() else clipboard.snapshot()
    clipboard.write_text(content)
    input_devices.press("ctrl+v")
    if before is not None:
        time.sleep(_PASTE_SECONDS)
        clipboard.restore(before)
