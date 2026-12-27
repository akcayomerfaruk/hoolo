"""What the computer looks like right now, for the triggers."""

from __future__ import annotations

from pathlib import Path

import psutil

from core.folding import normalize
from desktop import DesktopError, windows
from desktop.apps import ALIASES
from desktop.files import UNFINISHED, resolve_folder


class Sensors:
    def battery(self) -> tuple[int, bool] | None:
        """Charge in percent and whether the charger is connected."""
        state = psutil.sensors_battery()
        return (round(state.percent), bool(state.power_plugged)) if state else None

    def open_programs(self) -> list[tuple[str, str]]:
        return [(item.process, item.title) for item in windows.list_windows()]

    def files(self, folder: str) -> dict[str, tuple[int, float]]:
        """Finished files directly inside the folder, with size and time of change."""
        found = {}
        try:
            for item in resolve_folder(folder).iterdir():
                if item.name.startswith((".", "~$")) or item.suffix.casefold() in UNFINISHED or not item.is_file():
                    continue
                details = item.stat()
                found[item.name] = (details.st_size, details.st_mtime)
        except (OSError, DesktopError):
            return {}
        return found


def program_is_open(name: str, programs: list[tuple[str, str]]) -> bool:
    """`Visual Studio Code` runs as Code.exe, so the end of the title counts too."""
    wanted = normalize(name)
    names = {wanted, ALIASES.get(wanted, wanted)}
    for process, title in programs:
        label = normalize(process)
        if any(item == label or (len(item) > 3 and item in label) for item in names):
            return True
        if any(normalize(title) == item or normalize(title).endswith(f" {item}") for item in names):
            return True
    return False


def matches_extension(name: str, extensions: list[str]) -> bool:
    wanted = {f".{item.casefold().lstrip('.')}" for item in extensions}
    return not wanted or Path(name).suffix.casefold() in wanted
