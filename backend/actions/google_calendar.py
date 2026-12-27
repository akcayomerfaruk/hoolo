"""Lists, adds and deletes events in the user's primary Google calendar."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from typing import Any

from actions import ToolRisk, tool
from config.settings import Settings
from core.google_auth import GoogleAccess, GoogleUnavailable, build_service
from core.messages import text

logger = logging.getLogger(__name__)

CALENDAR = GoogleAccess(
    api="calendar",
    version="v3",
    scopes=("https://www.googleapis.com/auth/calendar",),
    secret_name="google-calendar-oauth-token",  # noqa: S106 - the name of the vault entry
    legacy_file="google_token.json",
)
_RANGES = {"today": (0, 1), "tomorrow": (1, 1), "week": (0, 7), "month": (0, 30)}


def _risk(args: dict[str, Any]) -> ToolRisk:
    action = str(args.get("action", "list")).casefold().strip()
    if action == "delete":
        return "delete"
    return "write" if action == "add" else "read"


def _summary(args: dict[str, Any]) -> str:
    action = str(args.get("action", "list")).casefold().strip()
    query = str(args.get("query", ""))
    if action == "add":
        name, start = query or text("Yeni Etkinlik", "New event"), args.get("start_time", "")
        return text(f"Takvime '{name}' etkinliği eklenecek: {start}", f"Add '{name}' to the calendar: {start}")
    if action == "delete":
        return text(
            f"Takvimden '{query}' adlı yaklaşan etkinlik silinecek. Birden fazla eşleşme olursa hiçbiri silinmez.",
            f"Delete the upcoming event '{query}' from the calendar. If several match, none is deleted.",
        )
    return text(f"Takvim etkinlikleri listelenecek: {query or 'today'}", f"List calendar events: {query or 'today'}")


def _local_midnight(days: int = 0) -> dt.datetime:
    today = dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return (today + dt.timedelta(days=days)).astimezone()


def _parse_local(value: str) -> dt.datetime:
    try:
        parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise GoogleUnavailable(
            text(
                "Etkinlik zamanı anlaşılamadı. 2026-08-09T14:00 biçiminde olmalı.",
                "The event time is unclear. It must look like 2026-08-09T14:00.",
            )
        ) from exc
    return parsed if parsed.tzinfo else parsed.astimezone()


def _start_text(event: dict[str, Any]) -> str:
    start = event.get("start") or {}
    if "dateTime" in start:
        return f"{_parse_local(start['dateTime']).astimezone():%d.%m.%Y %H:%M}"
    try:
        return f"{dt.date.fromisoformat(start.get('date', '')):%d.%m.%Y} (tüm gün)"
    except ValueError:
        return "zamanı belirsiz"


def list_events(service: Any, query: str) -> str:
    offset, days = _RANGES.get(query, _RANGES["month"])
    events = (
        service.events()
        .list(
            calendarId="primary",
            timeMin=_local_midnight(offset).isoformat(),
            timeMax=_local_midnight(offset + days).isoformat(),
            singleEvents=True,
            orderBy="startTime",
            maxResults=50,
        )
        .execute()
        .get("items", [])
    )
    if not events:
        return "Bu aralıkta etkinlik yok."
    return "\n".join(f"• {_start_text(event)}: {event.get('summary', 'Başlıksız etkinlik')}" for event in events)


def upcoming_events(service: Any, limit: int = 5) -> list[dict[str, Any]]:
    """The next events of the coming week, for the home page."""
    found = (
        service.events()
        .list(
            calendarId="primary",
            timeMin=dt.datetime.now().astimezone().isoformat(),
            timeMax=_local_midnight(7).isoformat(),
            singleEvents=True,
            orderBy="startTime",
            maxResults=limit,
        )
        .execute()
        .get("items", [])
    )
    return [
        {
            "title": event.get("summary") or text("Başlıksız etkinlik", "Untitled event"),
            "start": start.get("dateTime") or start.get("date", ""),
            "all_day": "dateTime" not in start,
        }
        for event in found
        if (start := event.get("start") or {})
    ]


def add_event(service: Any, title: str, start_time: str, end_time: str) -> str:
    if not start_time.strip():
        return "Hata: Etkinlik için başlangıç zamanı gerekli."
    start = _parse_local(start_time)
    end = _parse_local(end_time) if end_time.strip() else start + dt.timedelta(hours=1)
    if end <= start:
        return "Hata: Etkinliğin bitişi başlangıcından sonra olmalı."
    body = {
        "summary": title.strip() or "Yeni Etkinlik",
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": end.isoformat()},
    }
    created = service.events().insert(calendarId="primary", body=body).execute()
    return f"Etkinlik eklendi: {created.get('summary')} ({start:%d.%m.%Y %H:%M})"


def delete_event(service: Any, title: str) -> str:
    """Delete one upcoming event; anything ambiguous is left untouched."""
    wanted = title.strip()
    if not wanted:
        return "Hata: Silinecek etkinliğin adı gerekli."
    found = (
        service.events()
        .list(
            calendarId="primary",
            q=wanted,
            timeMin=dt.datetime.now().astimezone().isoformat(),
            singleEvents=True,
            orderBy="startTime",
            maxResults=20,
        )
        .execute()
        .get("items", [])
    )
    exact = [event for event in found if str(event.get("summary", "")).casefold() == wanted.casefold()]
    matches = exact or found
    if not matches:
        return f"'{wanted}' adlı yaklaşan bir etkinlik bulunamadı."
    if len(matches) > 1:
        options = "\n".join(f"• {_start_text(event)}: {event.get('summary', '')}" for event in matches[:10])
        return f"Birden fazla etkinlik eşleşti, hiçbiri silinmedi. Kullanıcıya hangisi olduğunu sor:\n{options}"
    service.events().delete(calendarId="primary", eventId=matches[0]["id"]).execute()
    return f"Etkinlik silindi: {matches[0].get('summary')} ({_start_text(matches[0])})"


def _run(action: str, query: str, start_time: str, end_time: str, credentials_path: str) -> str:
    try:
        service = build_service(CALENDAR, credentials_path)
        if action == "add":
            return add_event(service, query, start_time, end_time)
        if action == "delete":
            return delete_event(service, query)
        return list_events(service, query.lower().strip() or "today")
    except GoogleUnavailable as exc:
        return f"Hata: {exc}"
    except Exception:
        logger.exception("Google Takvim isteği tamamlanamadı.")
        return "Hata: Google Takvim isteği tamamlanamadı. Hesap bağlantısını ve interneti kontrol et."


@tool(
    description="Google Takvim'de etkinlikleri listeler, ekler veya tek bir yaklaşan etkinliği siler.",
    parameters={
        "action": {"type": "STRING", "enum": ["list", "add", "delete"]},
        "query": {
            "type": "STRING",
            "description": "list için today, tomorrow, week veya month; diğerlerinde etkinlik adı",
        },
        "start_time": {"type": "STRING", "description": "Yerel başlangıç zamanı, örn. 2026-08-09T14:00"},
        "end_time": {"type": "STRING", "description": "Bitiş zamanı (isteğe bağlı, varsayılan bir saat)"},
    },
    requires_config=["google_calendar_creds"],
    risk=_risk,
    declared_risks=["read", "write", "delete"],
    approval_summary=_summary,
    timeout_seconds=45,
)
async def calendar_control(action: str = "list", query: str = "today", start_time: str = "", end_time: str = "") -> str:
    normalized = action.lower().strip()
    if normalized not in {"list", "add", "delete"}:
        return "Hata: Geçersiz işlem. list, add veya delete kullan."
    credentials = Settings.load().google_calendar_creds
    return await asyncio.to_thread(_run, normalized, query, start_time, end_time, credentials)
