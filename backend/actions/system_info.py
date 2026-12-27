"""Reports the state of the computer in short sentences."""

from __future__ import annotations

import asyncio
import datetime as dt
import socket
from collections.abc import Callable
from pathlib import Path

import psutil

from actions import tool

_GB = 1024**3
_DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


def _cpu() -> str:
    return f"İşlemci: %{psutil.cpu_percent(interval=0.5):.0f} kullanımda, {psutil.cpu_count()} mantıksal çekirdek"


def _ram() -> str:
    memory = psutil.virtual_memory()
    return (
        f"Bellek: %{memory.percent:.0f} dolu, {memory.available / _GB:.1f} GB boş (toplam {memory.total / _GB:.1f} GB)"
    )


def _disk() -> str:
    usage = psutil.disk_usage(Path.home().anchor)
    return f"Disk: %{usage.percent:.0f} dolu, {usage.free / _GB:.1f} GB boş (toplam {usage.total / _GB:.0f} GB)"


def _battery() -> str:
    battery = psutil.sensors_battery()
    if battery is None:
        return "Pil: Bu bilgisayarda pil yok"
    if battery.power_plugged:
        return f"Pil: %{battery.percent:.0f}, şarja takılı"
    seconds = battery.secsleft
    remaining = f", yaklaşık {seconds // 3600} saat {seconds % 3600 // 60} dakika" if seconds and seconds > 0 else ""
    return f"Pil: %{battery.percent:.0f}, pilden çalışıyor{remaining}"


def _network() -> str:
    addresses = [
        address.address
        for name, items in psutil.net_if_addrs().items()
        for address in items
        if address.family == socket.AF_INET
        and not address.address.startswith(("127.", "169.254."))
        and getattr(psutil.net_if_stats().get(name), "isup", False)
    ]
    return f"Ağ: {socket.gethostname()}, yerel adres {', '.join(addresses) or 'yok (bağlı değil)'}"


def _time() -> str:
    return f"Saat: {dt.datetime.now():%H:%M}"


def _date() -> str:
    now = dt.datetime.now()
    return f"Tarih: {now:%d.%m.%Y} {_DAYS[now.weekday()]}"


_REPORTS: dict[str, Callable[[], str]] = {
    "date": _date,
    "time": _time,
    "cpu": _cpu,
    "ram": _ram,
    "disk": _disk,
    "battery": _battery,
    "network": _network,
}


@tool(
    description="Bilgisayarın durumunu söyler: işlemci, bellek, disk, pil, ağ, saat ve tarih.",
    parameters={"query": {"type": "STRING", "enum": [*_REPORTS, "all"]}},
    risk="read",
)
async def system_info(query: str = "all") -> str:
    wanted = query.lower().strip() or "all"
    if wanted != "all" and wanted not in _REPORTS:
        return f"Hata: Geçersiz sorgu. Seçenekler: {', '.join([*_REPORTS, 'all'])}"
    reports = _REPORTS.values() if wanted == "all" else [_REPORTS[wanted]]
    return "\n".join(await asyncio.gather(*(asyncio.to_thread(report) for report in reports)))
