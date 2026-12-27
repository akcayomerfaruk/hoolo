"""Answers 'what fills my disk' and 'why is my computer slow'."""

from __future__ import annotations

import asyncio

from actions import tool
from desktop import health

_MB, _GB = 1024**2, 1024**3


@tool(
    description=(
        "Diski neyin doldurduğunu (disk) veya bilgisayarı neyin yavaşlattığını (performance) gösterir. "
        "Hiçbir şeyi silmez veya kapatmaz."
    ),
    parameters={"topic": {"type": "STRING", "enum": ["disk", "performance"]}},
    risk="read",
    timeout_seconds=45,
)
async def computer_health(topic: str = "performance") -> str:
    if topic == "disk":
        report = await asyncio.to_thread(health.disk_report)
        lines = [f"Disk %{report['percent']:.0f} dolu, {report['free'] / _GB:.1f} GB boş. En büyük kişisel klasörler:"]
        lines += [
            f"- {item['name']}: {'en az ' if not item['complete'] else ''}{item['size'] / _GB:.1f} GB"
            for item in report["folders"]
        ]
        return "\n".join([*lines, f"Geçici dosyalar: {report['temporary'] / _GB:.1f} GB"])
    programs, startup = await asyncio.gather(
        asyncio.to_thread(health.busy_programs), asyncio.to_thread(health.startup_programs)
    )
    lines = ["En çok kaynak kullananlar:"]
    lines += [f"- {item['name']}: işlemci %{item['cpu']}, bellek {item['memory'] / _MB:.0f} MB" for item in programs]
    names = ", ".join(item["name"] for item in startup[:20]) or "yok"
    return "\n".join([*lines, f"Windows ile açılanlar ({len(startup)}): {names}"])
