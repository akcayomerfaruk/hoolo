"""Works with the Windows Clock app and browser tabs through UI automation.

Neither offers an interface for other programs, so a fixed PowerShell script reads
and presses their accessible controls. Only the actions listed there can run.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
from typing import Any

from core.runtime_paths import resource_root
from desktop import DesktopError, windows
from desktop.system import run_hidden

AUTOMATION_SCRIPT = resource_root() / "scripts" / "desktop_automation.ps1"
CLOCK_APP = "shell:AppsFolder\\Microsoft.WindowsAlarms_8wekyb3d8bbwe!App"
BROWSERS = {
    "edge": "Microsoft Edge",
    "microsoft edge": "Microsoft Edge",
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
}
REPEAT_DAYS = {"Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"}

Result = dict[str, Any]


def _failure(code: str, message: str) -> Result:
    return {"ok": False, "code": code, "message": message}


def resolve_browser(name: str) -> tuple[str, str] | None:
    """Return the script's name and the display name of a supported browser."""
    label = BROWSERS.get(name.casefold().strip())
    return (label.split()[-1].casefold(), label) if label else None


def _clean(value: str, limit: int) -> str:
    return " ".join(value.split())[:limit]


class WindowsDesktopCapability:
    def _run(self, *arguments: str, timeout_seconds: float = 8) -> Result:
        command = [
            "powershell.exe",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(AUTOMATION_SCRIPT),
            *arguments,
        ]
        try:
            completed = run_hidden(command, timeout_seconds)
        except DesktopError:
            return _failure("automation_timeout", "Masaüstü otomasyonu zaman aşımına uğradı.")
        if completed.returncode != 0:
            return _failure("automation_error", "Masaüstü otomasyonu güvenli biçimde tamamlanamadı.")
        try:
            result = json.loads(completed.stdout.strip())
        except json.JSONDecodeError:
            result = None
        if not isinstance(result, dict):
            return _failure("invalid_automation_result", "Masaüstü otomasyonu geçerli sonuç üretmedi.")
        return result

    @staticmethod
    def _clock_is_open() -> bool:
        titles = {"saat", "clock", "alarms & clock"}
        return any(item.title.casefold() in titles for item in windows.list_windows())

    @staticmethod
    def _open_clock() -> bool:
        try:
            subprocess.Popen(
                ["explorer.exe", CLOCK_APP],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            return False
        return True

    async def _run_clock_operation(self, action: str, *arguments: str) -> Result:
        """Open Clock only while Hoolo needs it; a window the user opened stays open."""
        was_open = await asyncio.to_thread(self._clock_is_open)
        if not was_open and not await asyncio.to_thread(self._open_clock):
            return _failure("launch_failed", "Windows Saat başlatılamadı.")
        try:
            # Clock can need several seconds before its controls become readable.
            for _ in range(24):
                result = await asyncio.to_thread(
                    self._run, "-Action", action, "-App", "clock", *arguments, timeout_seconds=15
                )
                if result.get("code") not in {"window_not_found", "not_ready"}:
                    return result
                await asyncio.sleep(0.5)
            return _failure("window_not_found", "Windows Saat zamanında açılmadı.")
        finally:
            if not was_open:
                await asyncio.to_thread(self._run, "-Action", "clock_close", "-App", "clock", timeout_seconds=5)

    async def create_clock_alarm(
        self, *, hour: int, minute: int, label: str, repeat_days: list[str] | None = None
    ) -> Result:
        if not isinstance(hour, int) or not 0 <= hour <= 23 or not isinstance(minute, int) or not 0 <= minute <= 59:
            return _failure("invalid_time", "Alarm saati geçersiz.")
        clean_label, days = _clean(label, 80), list(repeat_days or [])
        if not clean_label:
            return _failure("invalid_label", "Alarm başlığı boş olamaz.")
        if not set(days) <= REPEAT_DAYS or len(set(days)) != len(days):
            return _failure("invalid_repeat_days", "Tekrar günleri geçersiz.")
        return await self._run_clock_operation(
            "clock_create",
            *("-Hour", str(hour), "-Minute", str(minute), "-RepeatDays", ",".join(days), "-Label", clean_label),
        )

    async def delete_clock_alarm(self, *, label: str) -> Result:
        return await self._change_alarm("clock_delete", label)

    async def toggle_clock_alarm(self, *, label: str) -> Result:
        return await self._change_alarm("clock_toggle", label)

    async def _change_alarm(self, action: str, label: str) -> Result:
        clean_label = _clean(label, 80)
        if not clean_label:
            return _failure("invalid_label", "Alarm başlığı boş olamaz.")
        return await self._run_clock_operation(action, "-Label", clean_label)

    async def list_clock_alarms(self) -> Result:
        return await self._run_clock_operation("clock_list")

    async def list_browser_tabs(self, browser_id: str) -> Result:
        if resolve_browser(browser_id) is None:
            return _failure("app_not_allowed", "Yalnızca Edge ve Chrome sekmeleri okunabilir.")
        return await asyncio.to_thread(self._run, "-Action", "browser_tabs", "-App", browser_id)

    async def focus_browser_tab(self, browser_id: str, *, query: str) -> Result:
        if resolve_browser(browser_id) is None:
            return _failure("app_not_allowed", "Yalnızca Edge ve Chrome sekmeleri açılabilir.")
        clean_query = _clean(query, 160)
        if not clean_query:
            return _failure("query_required", "Sekme adı gerekli.")
        return await asyncio.to_thread(
            self._run, "-Action", "browser_focus_tab", "-App", browser_id, "-TabQuery", clean_query
        )


desktop_capability = WindowsDesktopCapability()
