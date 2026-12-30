"""Volume, brightness and media keys."""

from __future__ import annotations

import ctypes
import subprocess
from pathlib import Path
from typing import Any

from core.messages import text as localized
from desktop import DesktopError

_NO_WINDOW = 0x08000000
_KEYUP, _EXTENDED = 0x0002, 0x0001
_MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


def run_hidden(command: list[str], timeout: float = 15) -> subprocess.CompletedProcess[str]:
    """Run a Windows tool without flashing a console window."""
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise DesktopError(localized("Windows zamanında yanıt vermedi.", "Windows did not answer in time.")) from exc
    except OSError as exc:
        raise DesktopError(localized("Windows aracı başlatılamadı.", "The Windows tool could not be started.")) from exc


def run_powershell(script: str, timeout: float = 15) -> str:
    preamble = "[Console]::OutputEncoding=[Text.Encoding]::UTF8;$ErrorActionPreference='Stop';"
    result = run_hidden(
        ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", preamble + script], timeout
    )
    if result.returncode != 0:
        raise DesktopError(localized("Windows bu işlemi tamamlayamadı.", "Windows could not complete this."))
    return result.stdout.strip()


def script_command(script: Path, *arguments: str) -> list[str]:
    """One of Hoolo's own PowerShell scripts."""
    options = ("-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass")
    return ["powershell.exe", *options, "-File", str(script), *arguments]


def _endpoint() -> Any:
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()
    device = AudioUtilities.GetSpeakers()
    if device is None:
        raise DesktopError(localized("Ses çıkış aygıtı bulunamadı.", "No sound output was found."))
    return device.EndpointVolume


def get_volume() -> dict[str, Any]:
    endpoint = _endpoint()
    return {"level": round(endpoint.GetMasterVolumeLevelScalar() * 100), "muted": bool(endpoint.GetMute())}


def set_volume(level: int | None = None, *, muted: bool | None = None, change: int = 0) -> dict[str, Any]:
    endpoint = _endpoint()
    if change:
        level = round(endpoint.GetMasterVolumeLevelScalar() * 100) + change
    if level is not None:
        endpoint.SetMasterVolumeLevelScalar(max(0, min(100, level)) / 100, None)
        if muted is None and level > 0:
            endpoint.SetMute(0, None)
    if muted is not None:
        endpoint.SetMute(int(muted), None)
    return {"level": round(endpoint.GetMasterVolumeLevelScalar() * 100), "muted": bool(endpoint.GetMute())}


def _built_in_screen(wmi_class: str) -> Any:
    """Only built-in laptop screens expose their brightness to Windows."""
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()
    try:
        service = comtypes.client.CoGetObject("winmgmts:root/WMI", dynamic=True)
        return next(iter(service.InstancesOf(wmi_class)))
    except (comtypes.COMError, OSError, StopIteration) as exc:
        raise DesktopError(
            localized(
                "Bu ekranın parlaklığı yazılımla ayarlanamıyor. Ekranın kendi düğmelerini kullan.",
                "The brightness of this screen cannot be changed by software. Use the buttons on the screen.",
            )
        ) from exc


def get_brightness() -> int:
    return int(_built_in_screen("WmiMonitorBrightness").Properties_("CurrentBrightness").Value)


def set_brightness(level: int) -> int:
    safe = max(5, min(100, int(level)))
    screen = _built_in_screen("WmiMonitorBrightnessMethods")
    arguments = screen.Methods_("WmiSetBrightness").InParameters.SpawnInstance_()
    arguments.Properties_("Timeout").Value = 1
    arguments.Properties_("Brightness").Value = safe
    screen.ExecMethod_("WmiSetBrightness", arguments)
    return safe


def press_media_key(action: str) -> None:
    """The same keys as on a keyboard, so they work with every player."""
    if action not in _MEDIA_KEYS:
        raise DesktopError(localized("Geçersiz medya komutu.", "Unknown media command."))
    user32 = ctypes.WinDLL("user32")
    key = _MEDIA_KEYS[action]
    user32.keybd_event(key, 0, _EXTENDED, 0)
    user32.keybd_event(key, 0, _EXTENDED | _KEYUP, 0)
