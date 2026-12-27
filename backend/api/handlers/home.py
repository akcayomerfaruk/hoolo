"""The home page: weather, calendar and the player."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Annotated, Any, Literal

from pydantic import Field

from actions.google_calendar import CALENDAR, upcoming_events
from actions.weather import WeatherUnavailable, fetch_weather, overview
from api.connection import manager
from api.protocol import Context, Request, RequestError, Router
from config.settings import Settings
from core.google_auth import GoogleUnavailable, build_service
from core.messages import current_language, text
from desktop import DesktopError, media

logger = logging.getLogger(__name__)

router = Router(error_type="home.error")

_FRESH_SECONDS = 20 * 60


class WeatherRequest(Request):
    again: bool = False


class PlayingRequest(Request):
    # The track whose cover the page already has.
    known: Annotated[str, Field(max_length=40)] = ""


class PlayerCommand(Request):
    action: Literal["play_pause", "next", "previous", "stop"]


class _WeatherMemory:
    """Opening the page often must not ask the free service every time."""

    def __init__(self) -> None:
        self._place: tuple[str, ...] = ()
        self._at = 0.0
        self._found: dict[str, Any] | None = None

    async def get(self, location: str, coordinates: str, *, again: bool) -> dict[str, Any]:
        place = (location, coordinates, current_language())
        if again or self._found is None or place != self._place or time.monotonic() - self._at > _FRESH_SECONDS:
            self._found = overview(await fetch_weather(location, coordinates))
            self._place, self._at = place, time.monotonic()
        return self._found


weather_memory = _WeatherMemory()


@router.on("home.weather")
async def weather(context: Context, data: WeatherRequest) -> None:
    manager.spawn(_send_weather(context, data.again))


async def _send_weather(context: Context, again: bool) -> None:
    settings = Settings.load()
    if not settings.default_location:
        await context.reply("home.weather.result", place="", weather=None)
        return
    try:
        found = await weather_memory.get(settings.default_location, settings.default_coordinates, again=again)
    except WeatherUnavailable as exc:
        await context.reply("home.error", message=str(exc))
        return
    await context.reply("home.weather.result", place=settings.default_location, weather=found)


@router.on("home.events")
async def events(context: Context, data: Request) -> None:
    manager.spawn(_send_events(context))


async def _send_events(context: Context) -> None:
    try:
        found = await asyncio.to_thread(
            lambda: upcoming_events(build_service(CALENDAR, Settings.load().google_calendar_creds))
        )
    except GoogleUnavailable as exc:
        await context.reply("home.error", message=str(exc))
    except Exception:
        logger.exception("Takvim okunamadı.")
        await context.reply("home.error", message=text("Takvim okunamadı.", "The calendar could not be read."))
    else:
        await context.reply("home.events.result", events=found)


@router.on("media.playing")
async def playing(context: Context, data: PlayingRequest) -> None:
    await context.reply("media.playing.result", track=await media.now_playing(Settings.load().private_apps, data.known))


@router.on("media.control")
async def control(context: Context, data: PlayerCommand) -> None:
    try:
        await media.control(data.action)
    except DesktopError as exc:
        raise RequestError(str(exc)) from exc
    await context.reply("media.control.result")
