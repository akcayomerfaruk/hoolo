"""Hoolo's Python service as a folder next to the desktop app (starts faster than a single file)."""

import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

project_root = Path(SPEC).resolve().parent.parent
backend_root = project_root / "backend"
sys.path.insert(0, str(backend_root))

from core.version import VERSION

numbers = tuple(int(part) for part in re.findall(r"\d+", VERSION)[:3]) + (0,)
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("ProductName", "Hoolo"),
            StringStruct("FileDescription", "Hoolo background service"),
            StringStruct("FileVersion", VERSION),
            StringStruct("ProductVersion", VERSION),
            StringStruct("OriginalFilename", "hoolo-backend.exe"),
        ])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

hiddenimports = collect_submodules("winrt") + ["comtypes.stream"]
for package in ("actions", "api", "automations", "config", "core", "desktop", "documents", "memory", "providers"):
    hiddenimports += collect_submodules(package)

a = Analysis(
    [str(backend_root / "main.py")],
    pathex=[str(backend_root)],
    binaries=collect_dynamic_libs("vosk"),
    datas=[],
    hiddenimports=hiddenimports,
    # Tools for development, and voices whose licence or terms do not allow shipping them.
    excludes=["pytest", "_pytest", "mypy", "ruff", "tkinter", "openai_codex", "edge_tts", "pygame", "IPython", "matplotlib", "numpy"],
    noarchive=False,
)

# The Google library brings descriptions of hundreds of services; Hoolo uses two of them.
KEPT_SERVICES = {"calendar.v3.json", "gmail.v1.json"}
a.datas = [
    entry for entry in a.datas
    if "discovery_cache" not in entry[0] or not entry[0].endswith(".json") or Path(entry[0]).name in KEPT_SERVICES
]

exe = EXE(
    PYZ(a.pure),
    a.scripts,
    [],
    exclude_binaries=True,
    name="hoolo-backend",
    icon=str(project_root / "frontend" / "assets" / "hoolo.ico"),
    version=version_info,
    upx=False,
    console=False,
)
COLLECT(exe, a.binaries, a.datas, name="hoolo-backend", upx=False)
