"""Clipboard access and an optional history that lives only in memory."""

from __future__ import annotations

import ctypes
import threading
import time
from collections import deque
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any

from core.folding import fold
from core.messages import text as localized
from desktop import DesktopError

_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002
_HWND_MESSAGE = -3
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32.OpenClipboard.argtypes = [wintypes.HWND]
_user32.CreateWindowExW.restype = wintypes.HWND
_user32.CreateWindowExW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    *[ctypes.c_int] * 4,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    wintypes.LPVOID,
]
_user32.DestroyWindow.argtypes = [wintypes.HWND]
_user32.GetClipboardData.restype = wintypes.HANDLE
_user32.GetClipboardData.argtypes = [wintypes.UINT]
_user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
_user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
_user32.EnumClipboardFormats.argtypes = [wintypes.UINT]
_kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
_kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
_kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalLock.restype = wintypes.LPVOID
_kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalSize.restype = ctypes.c_size_t
_kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]

# These are not plain memory. Windows makes a bitmap again from the picture data beside it.
_DRAWING_HANDLES = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E, *range(0x300, 0x400)}
Snapshot = list[tuple[int, bytes]]

# Password managers mark what must never be stored; both names are Windows conventions.
_PRIVATE_FORMATS = ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")


class _Clipboard:
    """Holds the clipboard; writing needs a window as owner, even an invisible one."""

    def __init__(self, owner: int | None = None) -> None:
        self._owner = owner

    def __enter__(self) -> None:
        for _attempt in range(10):
            if _user32.OpenClipboard(self._owner):
                return
            time.sleep(0.02)
        raise DesktopError(
            localized(
                "Pano şu anda başka bir uygulama tarafından kullanılıyor.",
                "Another app is using the clipboard right now.",
            )
        )

    def __exit__(self, *_details: object) -> None:
        _user32.CloseClipboard()


def read_text(max_length: int = 200_000) -> str:
    with _Clipboard():
        handle = _user32.GetClipboardData(_CF_UNICODETEXT)
        if not handle:
            return ""
        pointer = _kernel32.GlobalLock(handle)
        if not pointer:
            return ""
        try:
            return ctypes.wstring_at(pointer, _kernel32.GlobalSize(handle) // 2).split("\0", 1)[0][:max_length]
        finally:
            _kernel32.GlobalUnlock(handle)


def _hand_over(name: int, data: bytes) -> None:
    """Put one format on the clipboard that is already open."""
    memory = _kernel32.GlobalAlloc(_GMEM_MOVEABLE, max(len(data), 1))
    pointer = _kernel32.GlobalLock(memory) if memory else None
    if pointer:
        ctypes.memmove(pointer, data, len(data))
        _kernel32.GlobalUnlock(memory)
        if _user32.SetClipboardData(name, memory):
            return  # Windows owns the memory from here on.
    if memory:
        _kernel32.GlobalFree(memory)
    raise DesktopError(localized("Panoya yazılamadı.", "The clipboard could not be written."))


def restore(content: Snapshot) -> None:
    """Replace the clipboard with what `snapshot` found."""
    owner = _user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, _HWND_MESSAGE, None, None, None)
    try:
        with _Clipboard(owner):
            _user32.EmptyClipboard()
            for name, data in content:
                _hand_over(name, data)
    finally:
        _user32.DestroyWindow(owner)


def write_text(text: str) -> None:
    restore([(_CF_UNICODETEXT, (text + "\0").encode("utf-16-le"))])


def snapshot(max_bytes: int = 64_000_000) -> Snapshot | None:
    """Everything on the clipboard, or None when it could not be given back completely."""
    content: Snapshot = []
    room = max_bytes
    with _Clipboard():
        name, formats = 0, 0
        while name := _user32.EnumClipboardFormats(name):
            formats += 1
            if name in _DRAWING_HANDLES:
                continue
            handle = _user32.GetClipboardData(name)
            pointer = _kernel32.GlobalLock(handle) if handle else None
            if not pointer:
                continue
            try:
                size = _kernel32.GlobalSize(handle)
                room -= size
                if room < 0:
                    return None
                content.append((name, ctypes.string_at(pointer, size)))
            finally:
                _kernel32.GlobalUnlock(handle)
    return content if content or not formats else None


def change_number() -> int:
    """Another number whenever any program changes the clipboard."""
    return int(_user32.GetClipboardSequenceNumber())


def is_private() -> bool:
    return any(_user32.IsClipboardFormatAvailable(_user32.RegisterClipboardFormatW(name)) for name in _PRIVATE_FORMATS)


@dataclass(frozen=True)
class ClipboardEntry:
    id: int
    text: str
    copied_at: float


class ClipboardHistory:
    """Recent texts for this run only; nothing is ever written to disk."""

    def __init__(self, capacity: int = 50, interval: float = 1.0) -> None:
        self._entries: deque[ClipboardEntry] = deque(maxlen=capacity)
        self._interval = interval
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._next_id = 1

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._watch, name="hoolo-clipboard", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
        self._thread = None
        self.clear()

    def add(self, text: str) -> None:
        if not text.strip():
            return
        with self._lock:
            for entry in [item for item in self._entries if item.text == text]:
                self._entries.remove(entry)
            self._entries.appendleft(ClipboardEntry(self._next_id, text, time.time()))
            self._next_id += 1

    def entries(self, query: str = "") -> list[dict[str, Any]]:
        wanted = fold(query).strip()
        with self._lock:
            return [
                {"id": item.id, "text": item.text[:2000], "copied_at": item.copied_at}
                for item in self._entries
                if wanted in fold(item.text)
            ]

    def restore(self, entry_id: int) -> str:
        with self._lock:
            entry = next((item for item in self._entries if item.id == entry_id), None)
        if entry is None:
            raise DesktopError(localized("Pano kaydı bulunamadı.", "This clipboard entry no longer exists."))
        write_text(entry.text)
        return entry.text

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def _watch(self) -> None:
        sequence = change_number()
        while not self._stop.wait(self._interval):
            current = change_number()
            if current == sequence:
                continue
            sequence = current
            try:
                if not is_private():
                    self.add(read_text(20_000))
            except DesktopError:
                sequence = -1  # Another program holds the clipboard; try again next time.


clipboard_history = ClipboardHistory()
