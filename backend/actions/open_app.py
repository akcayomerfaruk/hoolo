"""Opens any program that is in the Start menu."""

from __future__ import annotations

import asyncio

from actions import tool
from desktop import DesktopError
from desktop.apps import open_installed_app


@tool(
    description="Bilgisayarda yüklü bir uygulamayı adıyla başlatır (Başlat menüsündeki her uygulama).",
    parameters={"app_name": {"type": "STRING", "description": "Uygulamanın adı, örn. Spotify, Excel, Hesap Makinesi"}},
    risk="open",
)
async def open_app(app_name: str) -> str:
    try:
        app = await asyncio.to_thread(open_installed_app, app_name)
    except DesktopError as exc:
        return f"Hata: {exc}"
    return f"Uygulama başlatıldı: {app.name}"
