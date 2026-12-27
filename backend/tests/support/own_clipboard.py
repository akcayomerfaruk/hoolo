"""Run by a test in its own process: a separate window station has a clipboard of its own."""

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.CreateWindowStationW.restype = wintypes.HANDLE
user32.CreateWindowStationW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
user32.CreateDesktopW.restype = wintypes.HANDLE
user32.CreateDesktopW.argtypes = [
    *[wintypes.LPCWSTR] * 2,
    wintypes.LPVOID,
    *[wintypes.DWORD] * 2,
    wintypes.LPVOID,
]
user32.SetProcessWindowStation.argtypes = [wintypes.HANDLE]
user32.SetThreadDesktop.argtypes = [wintypes.HANDLE]

ALL = 0x10000000
station = user32.CreateWindowStationW(None, 0, ALL, None)
if not station or not user32.SetProcessWindowStation(station):
    sys.stdout.write("unavailable")
    sys.exit()
desktop = user32.CreateDesktopW("hoolo-test", None, None, 0, ALL, None)
if not desktop or not user32.SetThreadDesktop(desktop):
    sys.stdout.write("unavailable")
    sys.exit()

from desktop import clipboard  # noqa: E402

# Windows gives every program of this user the same second station, so it may not be empty.
clipboard.restore([])
assert clipboard.snapshot() == []
html = user32.RegisterClipboardFormatW("HTML Format")
content = [(13, "Merhaba dünya 🌍\0".encode("utf-16-le")), (html, b"<b>Merhaba</b>\0")]
clipboard.restore(content)
before = clipboard.snapshot()
assert before is not None
found = dict(before)
assert found[13].startswith(content[0][1]) and found[html].startswith(content[1][1])
number = clipboard.change_number()
clipboard.write_text("ara yazı")
assert clipboard.read_text() == "ara yazı" and clipboard.change_number() != number
assert html not in dict(clipboard.snapshot() or [])
clipboard.restore(before)
assert clipboard.read_text() == "Merhaba dünya 🌍" and dict(clipboard.snapshot() or [])[html] == found[html]
assert clipboard.snapshot(max_bytes=4) is None
clipboard.restore([])
sys.stdout.write("ok")
