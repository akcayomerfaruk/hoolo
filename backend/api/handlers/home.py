"""The home page: weather, calendar and the player."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Annotated, Any, Literal

from pydantic import Field

from actions.google_calendar import CALENDAR, upcoming_events
from actions.weather import WeatherUnavailable, fetch_weather, overview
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


@router.on("home.weather", slow=True)
async def weather(context: Context, data: WeatherRequest) -> None:
    settings = Settings.load()
    if not settings.default_location:
        await context.reply("home.weather.result", place="", weather=None)
        return
    try:
        found = await weather_memory.get(settings.default_location, settings.default_coordinates, again=data.again)
    except WeatherUnavailable as exc:
        raise RequestError(str(exc)) from exc
    await context.reply("home.weather.result", place=settings.default_location, weather=found)


@router.on("home.events", slow=True)
async def events(context: Context, data: Request) -> None:
    try:
        found = await asyncio.to_thread(
            lambda: upcoming_events(build_service(CALENDAR, Settings.load().google_calendar_creds))
        )
    except GoogleUnavailable as exc:
        raise RequestError(str(exc)) from exc
    except Exception as exc:
        logger.exception("Takvim okunamadı.")
        raise RequestError(text("Takvim okunamadı.", "The calendar could not be read.")) from exc
    await context.reply("home.events.result", events=found)


@router.on("media.playing", slow=True)
async def playing(context: Context, data: PlayingRequest) -> None:
    await context.reply("media.playing.result", track=await media.now_playing(Settings.load().private_apps, data.known))


@router.on("media.control", slow=True)
async def control(context: Context, data: PlayerCommand) -> None:
    try:
        await media.control(data.action)
    except DesktopError as exc:
        raise RequestError(str(exc)) from exc
    await context.reply("media.control.result")
