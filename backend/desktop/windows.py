"""Finds, arranges and remembers the positions of open windows."""

from __future__ import annotations

import ctypes
import os
from collections.abc import Iterable
from ctypes import wintypes
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

import psutil

from core.folding import fold
from core.messages import text
from desktop import DesktopError

Placement = Literal["left", "right", "top", "bottom", "maximize", "minimize", "restore", "center"]
PLACEMENTS: tuple[str, ...] = ("left", "right", "top", "bottom", "maximize", "minimize", "restore", "center")

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dwmapi = ctypes.WinDLL("dwmapi")
_ENUM_CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_MONITOR_CALLBACK = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
)
_user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.MonitorFromWindow.restype = wintypes.HMONITOR
_user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
_user32.GetForegroundWindow.restype = wintypes.HWND

_SW_MAXIMIZE, _SW_MINIMIZE, _SW_RESTORE = 3, 6, 9
_GWL_EXSTYLE, _WS_EX_TOOLWINDOW = -20, 0x80
_SEE_THROUGH = 0x80000 | 0x20  # layered, or letting clicks through
_DWMWA_EXTENDED_FRAME_BOUNDS, _DWMWA_CLOAKED = 9, 14
_TERMINALS = {
    *("windowsterminal", "openconsole", "conhost", "cmd", "powershell", "pwsh", "powershell_ise", "wsl", "bash"),
    *("mintty", "putty", "kitty", "alacritty", "wezterm-gui", "hyper", "tabby", "warp", "conemu64", "cmder"),
}
_SWP_NOZORDER_NOACTIVATE = 0x0004 | 0x0010
_WM_CLOSE = 0x0010


class _MonitorInfo(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
    )


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    width: int
    height: int

    @classmethod
    def from_rect(cls, rect: wintypes.RECT) -> Box:
        return cls(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)


@dataclass(frozen=True)
class Window:
    handle: int
    title: str
    process: str
    box: Box
    minimized: bool
    maximized: bool
    pid: int = 0
    see_through: bool = False

    @property
    def is_own(self) -> bool:
        """Whether this is one of Hoolo's windows; they belong to the program that started this service."""
        return self.pid != 0 and str(self.pid) == os.environ.get("HOOLO_PARENT_PID")

    @property
    def runs_commands(self) -> bool:
        """Text written into a terminal is carried out, line by line."""
        return self.process.casefold() in _TERMINALS

    def public(self) -> dict[str, Any]:
        return {"title": self.title, "process": self.process, "minimized": self.minimized}


def _process_id(handle: int) -> int:
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    return pid.value


def _process_name(pid: int) -> str:
    try:
        return Path(psutil.Process(pid).name()).stem
    except (psutil.Error, ValueError):
        return ""


def describe_window(handle: int | None) -> Window | None:
    if not handle or not _user32.IsWindow(handle):
        return None
    title = ctypes.create_unicode_buffer(_user32.GetWindowTextLengthW(handle) + 1)
    _user32.GetWindowTextW(handle, title, len(title))
    rect = wintypes.RECT()
    _user32.GetWindowRect(handle, ctypes.byref(rect))
    pid = _process_id(handle)
    return Window(
        handle=handle,
        title=title.value,
        process=_process_name(pid),
        box=Box.from_rect(rect),
        minimized=bool(_user32.IsIconic(handle)),
        maximized=bool(_user32.IsZoomed(handle)),
        pid=pid,
        see_through=bool(_user32.GetWindowLongPtrW(handle, _GWL_EXSTYLE) & _SEE_THROUGH),
    )


def list_windows() -> list[Window]:
    """Windows a person would see on the taskbar, front-most first."""
    found: list[Window] = []

    def visit(handle: int, _parameter: int) -> bool:
        if not _user32.GetWindowTextLengthW(handle) or not _user32.IsWindowVisible(handle):
            return True
        if _user32.GetWindowLongPtrW(handle, _GWL_EXSTYLE) & _WS_EX_TOOLWINDOW:
            return True
        cloaked = wintypes.DWORD()
        _dwmapi.DwmGetWindowAttribute(handle, _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        if cloaked.value:
            return True
        window = describe_window(handle)
        if window and not (window.title == "Program Manager" and window.process.casefold() == "explorer"):
            found.append(window)
        return True

    _user32.EnumWindows(_ENUM_CALLBACK(visit), 0)
    return found


def find_window(query: str, windows: Iterable[Window] | None = None) -> Window:
    """The best match by process name or title; an empty query means the front window."""
    candidates = list(windows if windows is not None else list_windows())
    wanted = fold(query).strip()
    if not candidates:
        raise DesktopError(text("Açık pencere yok.", "No windows are open."))
    if not wanted:
        return candidates[0]
    checks = (
        lambda item: fold(item.process) == wanted,
        lambda item: fold(item.title) == wanted,
        lambda item: wanted in fold(item.title),
        lambda item: wanted in fold(item.process),
    )
    for check in checks:
        for window in candidates:
            if check(window):
                return window
    raise DesktopError(
        text(f"'{query}' adlı açık bir pencere bulunamadı.", f"No open window named '{query}' was found.")
    )


def _monitor(handle: int) -> _MonitorInfo:
    monitor = _user32.MonitorFromWindow(handle, 2)
    info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    if not _user32.GetMonitorInfoW(wintypes.HMONITOR(monitor), ctypes.byref(info)):
        raise DesktopError(text("Ekran bilgisi okunamadı.", "The screen information could not be read."))
    return info


def work_area(handle: int = 0) -> Box:
    """The monitor space without the taskbar, for the monitor that holds the window."""
    return Box.from_rect(_monitor(handle).work)


def monitor_area(handle: int = 0) -> Box:
    """The whole monitor that holds the window."""
    return Box.from_rect(_monitor(handle).monitor)


def target_box(area: Box, placement: str) -> Box:
    half_width, half_height = area.width // 2, area.height // 2
    boxes = {
        "left": Box(area.x, area.y, half_width, area.height),
        "right": Box(area.x + half_width, area.y, area.width - half_width, area.height),
        "top": Box(area.x, area.y, area.width, half_height),
        "bottom": Box(area.x, area.y + half_height, area.width, area.height - half_height),
        "center": Box(area.x + area.width // 6, area.y + area.height // 10, area.width * 2 // 3, area.height * 4 // 5),
    }
    return boxes[placement]


def grid_boxes(area: Box, count: int) -> list[Box]:
    """Split the screen evenly: 2 side by side, 3 in columns, 4 in quarters, up to 6."""
    columns = {1: 1, 2: 2, 3: 3, 4: 2, 5: 3, 6: 3}[count]
    rows = -(-count // columns)
    boxes = []
    for index in range(count):
        row, column = divmod(index, columns)
        in_row = min(columns, count - row * columns)
        width, height = area.width // in_row, area.height // rows
        boxes.append(Box(area.x + column * width, area.y + row * height, width, height))
    return boxes


def _move(window: Window, box: Box) -> None:
    if window.minimized or window.maximized:
        _user32.ShowWindow(window.handle, _SW_RESTORE)
    # Windows adds an invisible border around the visible frame; compensate for it.
    outer, frame = wintypes.RECT(), wintypes.RECT()
    _user32.GetWindowRect(window.handle, ctypes.byref(outer))
    if _dwmapi.DwmGetWindowAttribute(
        window.handle, _DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(frame), ctypes.sizeof(frame)
    ):
        frame = outer
    left, top = frame.left - outer.left, frame.top - outer.top
    right, bottom = outer.right - frame.right, outer.bottom - frame.bottom
    moved = _user32.SetWindowPos(
        window.handle,
        None,
        box.x - left,
        box.y - top,
        box.width + left + right,
        box.height + top + bottom,
        _SWP_NOZORDER_NOACTIVATE,
    )
    if not moved:
        raise DesktopError(
            text(
                f"'{window.title}' penceresi taşınamadı. Yönetici olarak çalışıyor olabilir.",
                f"The window '{window.title}' could not be moved. It may be running as administrator.",
            )
        )


def place_window(query: str, placement: str) -> Window:
    if placement not in PLACEMENTS:
        raise DesktopError(text("Geçersiz pencere yerleşimi.", "Unknown window position."))
    window = find_window(query)
    commands = {"maximize": _SW_MAXIMIZE, "minimize": _SW_MINIMIZE, "restore": _SW_RESTORE}
    if placement in commands:
        _user32.ShowWindow(window.handle, commands[placement])
    else:
        _move(window, target_box(work_area(window.handle), placement))
    return window


def tile_windows(queries: list[str]) -> list[Window]:
    """Arrange the named windows, or the front ones, side by side."""
    windows = [item for item in list_windows() if not item.minimized]
    chosen = [find_window(query) for query in queries] if queries else windows[:4]
    chosen = list({item.handle: item for item in chosen}.values())[:6]
    if len(chosen) < 2:
        raise DesktopError(
            text(
                "Yan yana dizmek için en az iki açık pencere gerekli.",
                "At least two open windows are needed for tiling.",
            )
        )
    for window, box in zip(chosen, grid_boxes(work_area(chosen[0].handle), len(chosen)), strict=True):
        _move(window, box)
    return chosen


def front_window() -> Window | None:
    return describe_window(_user32.GetForegroundWindow())


def focus_window(query: str) -> Window:
    return bring_to_front(find_window(query))


def bring_to_front(window: Window) -> Window:
    if window.minimized:
        _user32.ShowWindow(window.handle, _SW_RESTORE)
    if not _user32.SetForegroundWindow(window.handle):
        # Windows blocks background programs from taking the focus; a short
        # attach to the current foreground thread is the documented way around it.
        kernel32 = ctypes.WinDLL("kernel32")
        foreground = _user32.GetWindowThreadProcessId(_user32.GetForegroundWindow(), None)
        current = kernel32.GetCurrentThreadId()
        _user32.AttachThreadInput(current, foreground, True)
        try:
            _user32.BringWindowToTop(window.handle)
            _user32.SetForegroundWindow(window.handle)
        finally:
            _user32.AttachThreadInput(current, foreground, False)
    return window


def close_window(query: str) -> Window:
    """Ask the program to close, exactly like clicking X: it can still ask to save."""
    if not query.strip():
        raise DesktopError(text("Kapatılacak pencerenin adı gerekli.", "Which window should be closed?"))
    window = find_window(query)
    _user32.PostMessageW(window.handle, _WM_CLOSE, 0, 0)
    return window


def minimize_all() -> int:
    windows = [item for item in list_windows() if not item.minimized]
    for window in windows:
        _user32.ShowWindow(window.handle, _SW_MINIMIZE)
    return len(windows)


def capture_layout() -> list[dict[str, Any]]:
    """Positions by program, so the same layout can be restored another day."""
    return [
        {"process": item.process, "title": item.title[:200], "box": asdict(item.box), "maximized": item.maximized}
        for item in list_windows()
        if item.process and not item.minimized
    ]


def apply_layout(layout: list[dict[str, Any]]) -> tuple[int, list[str]]:
    """Return how many windows moved and which programs were not open."""
    available = list_windows()
    moved, missing = 0, []
    for saved in layout:
        same_program = [item for item in available if item.process.casefold() == str(saved["process"]).casefold()]
        if not same_program:
            missing.append(str(saved["process"]))
            continue
        window = next((item for item in same_program if item.title == saved.get("title")), same_program[0])
        available.remove(window)
        # Saved values are outer window sizes, so they are applied without the border correction.
        if window.minimized or window.maximized:
            _user32.ShowWindow(window.handle, _SW_RESTORE)
        box = Box(**saved["box"])
        _user32.SetWindowPos(window.handle, None, box.x, box.y, box.width, box.height, _SWP_NOZORDER_NOACTIVATE)
        if saved.get("maximized"):
            _user32.ShowWindow(window.handle, _SW_MAXIMIZE)
        moved += 1
    return moved, sorted(set(missing))
