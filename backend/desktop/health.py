"""Explains what fills the disk and what slows the computer down. Changes nothing."""

from __future__ import annotations

import os
import tempfile
import time
import winreg
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import psutil

from desktop.files import profile_folder

SCAN_SECONDS = 20.0


def folder_size(root: Path, deadline: float) -> tuple[int, bool]:
    """Size in bytes, and whether the whole folder was read in time."""
    total, pending = 0, [str(root)]
    while pending:
        if time.monotonic() > deadline:
            return total, False
        try:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    if entry.is_symlink() or entry.is_junction():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(entry.path)
                    else:
                        total += entry.stat(follow_symlinks=False).st_size
        except OSError:
            continue
    return total, True


def disk_report(root: Path | None = None, limit: int = 10) -> dict[str, Any]:
    base = root or profile_folder()
    usage = psutil.disk_usage(base.anchor)
    deadline = time.monotonic() + SCAN_SECONDS
    folders = [
        Path(entry.path)
        for entry in os.scandir(base)
        if entry.is_dir(follow_symlinks=False) and not entry.is_symlink() and not entry.is_junction()
    ]
    with ThreadPoolExecutor(max_workers=6) as pool:
        sizes = list(pool.map(lambda folder: folder_size(folder, deadline), folders))
    items = [
        {"name": folder.name, "path": str(folder), "size": size, "complete": complete}
        for folder, (size, complete) in zip(folders, sizes, strict=True)
    ]
    temporary, _complete = folder_size(Path(tempfile.gettempdir()), time.monotonic() + 5)
    return {
        "total": usage.total,
        "free": usage.free,
        "percent": usage.percent,
        "folders": sorted(items, key=lambda item: int(str(item["size"])), reverse=True)[:limit],
        "temporary": temporary,
    }


def busy_programs(limit: int = 8, sample_seconds: float = 1.0) -> list[dict[str, Any]]:
    """Processor and memory use, with all processes of one program added together."""
    processes = []
    for process in psutil.process_iter(["name"]):
        try:
            process.cpu_percent()
            processes.append(process)
        except psutil.Error:
            continue
    time.sleep(sample_seconds)
    cores = psutil.cpu_count() or 1
    programs: dict[str, dict[str, Any]] = {}
    for process in processes:
        name = Path(process.info["name"] or "").stem
        if not name or name in {"System Idle Process", "System", "Registry", "Memory Compression"}:
            continue
        try:
            cpu, memory = process.cpu_percent() / cores, process.memory_info().rss
        except psutil.Error:
            continue
        program = programs.setdefault(name, {"name": name, "cpu": 0.0, "memory": 0, "processes": 0})
        program["cpu"] += cpu
        program["memory"] += memory
        program["processes"] += 1
    total_memory = psutil.virtual_memory().total
    ranked = sorted(programs.values(), key=lambda item: item["cpu"] / 100 + item["memory"] / total_memory, reverse=True)
    return [{**item, "cpu": round(item["cpu"], 1)} for item in ranked[:limit]]


def startup_programs() -> list[dict[str, str]]:
    found = []
    for hive, scope in ((winreg.HKEY_CURRENT_USER, "user"), (winreg.HKEY_LOCAL_MACHINE, "computer")):
        try:
            with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                count = winreg.QueryInfoKey(key)[1]
                found += [{"name": str(winreg.EnumValue(key, index)[0]), "scope": scope} for index in range(count)]
        except OSError:
            continue
    return found
