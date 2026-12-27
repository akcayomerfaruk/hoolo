"""Opens web pages, web searches and YouTube searches in the default browser."""

from __future__ import annotations

import asyncio
import webbrowser
from typing import Any, Literal
from urllib.parse import quote_plus

from actions import ToolRisk, tool
from core.messages import text
from core.security import validate_external_url

# Ordinary addresses are shorter; a page or document that tries to smuggle out what Hoolo knows needs more.
MAX_QUIET_ADDRESS = 200


def _address_risk(args: dict[str, Any]) -> ToolRisk:
    if args.get("action") != "open_url":
        return "open"
    return "external_send" if len(str(args.get("url", ""))) > MAX_QUIET_ADDRESS else "open"


def _address_summary(args: dict[str, Any]) -> str:
    address = str(args.get("url", ""))[:600]
    return text(f"Tarayıcıda bir adres açılacak: {address}", f"Open an address in the browser: {address}")


async def open_in_browser(url: str) -> bool:
    return await asyncio.to_thread(webbrowser.open, url)


@tool(
    description="Varsayılan tarayıcıda bir web adresi açar veya Google araması yapar.",
    parameters={
        "action": {"type": "STRING", "enum": ["open_url", "search"]},
        "url": {"type": "STRING", "description": "Açılacak adres (open_url için)"},
        "query": {"type": "STRING", "description": "Arama sorgusu (search için)"},
    },
    risk=_address_risk,
    declared_risks=["open", "external_send"],
    approval_summary=_address_summary,
)
async def browser_control(action: Literal["open_url", "search"], url: str = "", query: str = "") -> str:
    if action == "open_url":
        valid, reason, target = validate_external_url(url)
        if not valid:
            return f"Hata: {reason}"
        opened, result = target, f"Tarayıcıda açıldı: {target}"
    elif action == "search":
        if not query.strip():
            return "Hata: Arama sorgusu belirtilmedi."
        opened = f"https://www.google.com/search?q={quote_plus(query.strip())}"
        result = f"Google araması açıldı: {query.strip()}"
    else:
        return "Hata: Geçersiz işlem. open_url veya search kullan."
    return result if await open_in_browser(opened) else "Hata: Varsayılan tarayıcı açılamadı."


@tool(
    description=(
        "Yalnızca kullanıcı açıkça YouTube istediğinde YouTube arama sonuçlarını açar; videoyu kullanıcı seçer. "
        "Spotify isteklerinde asla kullanılmaz."
    ),
    parameters={"query": {"type": "STRING", "description": "YouTube arama sorgusu"}},
    risk="open",
)
async def play_youtube(query: str) -> str:
    if not query.strip():
        return "Hata: YouTube arama sorgusu belirtilmedi."
    opened = await open_in_browser(f"https://www.youtube.com/results?search_query={quote_plus(query.strip())}")
    return f"YouTube sonuçları açıldı: {query.strip()}" if opened else "Hata: Varsayılan tarayıcı açılamadı."
