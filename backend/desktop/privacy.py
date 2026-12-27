"""Windows Hoolo must never look at, such as password managers and banks."""

from __future__ import annotations

from core.folding import fold
from core.messages import text
from desktop.windows import Window


def private_names(setting: str) -> list[str]:
    return [name for part in setting.split(",") if len(name := fold(part).strip()) > 1]


def is_private_window(window: Window, setting: str) -> bool:
    """A name on the list matches the program or any part of the window title, such as a page in the browser."""
    names = f"{fold(window.process)}\n{fold(window.title)}"
    return any(name in names for name in private_names(setting))


def private_message(window: Window) -> str:
    return text(
        f"“{window.process}” gizli uygulamalar listesinde; Hoolo buraya bakmaz.",
        f"“{window.process}” is on the list of private apps; Hoolo does not look there.",
    )
