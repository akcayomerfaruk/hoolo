"""Every program in the Start menu can be opened by its name."""

from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from dataclasses import dataclass

from core.folding import normalize
from core.messages import text
from desktop import DesktopError
from desktop.system import run_powershell

CACHE_SECONDS = 600

# Common Turkish and short names for programs Windows lists under another name.
ALIASES = {
    "hesap makinesi": "calculator",
    "calculator": "hesap makinesi",
    "not defteri": "notepad",
    "notepad": "not defteri",
    "saat": "clock",
    "clock": "saat",
    "dosya gezgini": "file explorer",
    "explorer": "file explorer",
    "file explorer": "dosya gezgini",
    "ayarlar": "settings",
    "settings": "ayarlar",
    "kamera": "camera",
    "takvim": "calendar",
    "fotograflar": "photos",
    "gorev yoneticisi": "task manager",
    "vscode": "visual studio code",
    "vs code": "visual studio code",
    "edge": "microsoft edge",
    "chrome": "google chrome",
    "komut istemi": "command prompt",
    "cmd": "command prompt",
}
# Uninstallers and help pages share the Start menu with real programs.
_NOISE = re.compile(r"uninstall|kaldır|readme|yardım dosyası|release notes|website", re.IGNORECASE)


@dataclass(frozen=True)
class InstalledApp:
    name: str
    app_id: str


class AppCatalog:
    def __init__(self) -> None:
        self._apps: list[InstalledApp] = []
        self._loaded_at = 0.0
        self._lock = threading.Lock()

    def _load(self) -> list[InstalledApp]:
        raw = run_powershell("Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress", timeout=20)
        try:
            entries = json.loads(raw or "[]")
        except json.JSONDecodeError as exc:
            raise DesktopError(text("Yüklü uygulamalar okunamadı.", "The installed apps could not be read.")) from exc
        entries = entries if isinstance(entries, list) else [entries]
        apps = [
            InstalledApp(str(item["Name"]), str(item["AppID"]))
            for item in entries
            if item.get("Name") and item.get("AppID") and not _NOISE.search(str(item["Name"]))
        ]
        return sorted(apps, key=lambda app: normalize(app.name))

    def all(self) -> list[InstalledApp]:
        with self._lock:
            if not self._apps or time.monotonic() - self._loaded_at > CACHE_SECONDS:
                self._apps = self._load()
                self._loaded_at = time.monotonic()
            return list(self._apps)

    def find(self, query: str) -> InstalledApp:
        wanted = normalize(query)
        if not wanted:
            raise DesktopError(text("Açılacak uygulamanın adı gerekli.", "Which app should be opened?"))
        apps = [(normalize(app.name), app) for app in self.all()]
        for name in dict.fromkeys((wanted, ALIASES.get(wanted, wanted))):
            for matches in (
                [app for label, app in apps if label == name],
                [app for label, app in apps if label.startswith(name)],
                [app for label, app in apps if set(name.split()) <= set(label.split())],
                [app for label, app in apps if len(name) > 3 and name in label],
            ):
                if matches:
                    return min(matches, key=lambda app: len(app.name))
        close = [app.name for label, app in apps if any(word in label for word in wanted.split() if len(word) > 2)]
        hint = f" Şunu mu demek istedin: {', '.join(close[:5])}?" if close else ""
        raise DesktopError(
            text(f"'{query}' adlı bir uygulama bulunamadı.{hint}", f"No app named '{query}' was found.{hint}")
        )


app_catalog = AppCatalog()


def open_installed_app(query: str) -> InstalledApp:
    app = app_catalog.find(query)
    try:
        subprocess.Popen(
            ["explorer.exe", f"shell:AppsFolder\\{app.app_id}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise DesktopError(text(f"{app.name} başlatılamadı.", f"{app.name} could not be started.")) from exc
    return app
