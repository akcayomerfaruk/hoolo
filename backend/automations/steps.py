"""Carries out one automation step at a time."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from actions.browser import open_in_browser
from actions.gmail import gmail_digest
from actions.google_calendar import calendar_control
from actions.weather import WeatherUnavailable, describe_current, fetch_weather
from automations import model
from config.settings import Settings
from core.bus import bus
from core.messages import text
from core.research import ResearchService
from desktop import DesktopError, apps, changes, power, system, windows
from memory import desktop_state
from memory.notes import due_todos

logger = logging.getLogger(__name__)

_DAYS_TR = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
_DAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


class StepFailed(RuntimeError):
    """The step could not be done; the text says why."""


def greeting(now: dt.datetime) -> str:
    if now.hour < 12:
        return text("Günaydın.", "Good morning.")
    if now.hour < 18:
        return text("İyi günler.", "Good afternoon.")
    return text("İyi akşamlar.", "Good evening.")


class StepRunner:
    def __init__(
        self,
        settings: Settings,
        *,
        speak: Callable[[str], Awaitable[None]],
        ask: Callable[[str], Awaitable[str]],
    ) -> None:
        self.settings = settings
        self._speak = speak
        self._ask_model = ask

    async def run(self, step: Any, values: dict[str, str]) -> str:
        """Return a short result, or raise StepFailed. `values` fills {dosya} and {file}."""
        handler = getattr(self, f"_{step.kind}")
        try:
            return str(await handler(step, values))
        except (DesktopError, OSError, ValueError) as exc:
            raise StepFailed(str(exc)) from exc

    async def _say_aloud(self, words: str) -> None:
        try:
            await asyncio.wait_for(self._speak(words), timeout=180)
        except Exception as exc:  # noqa: BLE001 - the written result stays useful without a speaker
            logger.warning("Otomasyon metni seslendirilemedi: %s", exc)

    async def _briefing(self, step: model.BriefingStep, _values: dict[str, str]) -> str:
        parts: list[str] = []
        failures: list[str] = []
        for item in step.items:
            try:
                parts.append(await self._briefing_item(item))
            except (StepFailed, WeatherUnavailable) as exc:
                failures.append(str(exc))
        if not parts:
            raise StepFailed(" ".join(failures))
        summary = "\n".join(parts)
        await self._say_aloud(summary)
        return "\n".join([summary, *failures])

    async def _briefing_item(self, item: str) -> str:
        now = dt.datetime.now()
        if item == "greeting":
            return greeting(now)
        if item == "time":
            return text(
                f"Bugün {_DAYS_TR[now.weekday()]}, {now:%d.%m.%Y}. Saat {now:%H:%M}.",
                f"Today is {_DAYS_EN[now.weekday()]}, {now:%Y-%m-%d}. It is {now:%H:%M}.",
            )
        if item == "weather":
            location, coordinates = self.settings.default_location, self.settings.default_coordinates
            if not location:
                return text(
                    "Hava durumu için Ayarlar'dan şehrini seç.", "Choose your city in the settings for the weather."
                )
            data = await fetch_weather(location, coordinates)
            return describe_current(data, location, is_exact=bool(coordinates))
        if item == "todos":
            todos = await asyncio.to_thread(due_todos)
            if not todos:
                return text("Bugün için yapılacak iş yok.", "There is nothing to do today.")
            titles = ", ".join(str(todo["title"]) for todo in todos[:8])
            return text(f"Yapılacaklar ({len(todos)}): {titles}.", f"To do ({len(todos)}): {titles}.")
        if item == "news":
            return await ResearchService().briefing(topic="technology", limit=3)
        if not self.settings.has_google_calendar():
            raise StepFailed(text("Google hesabı bağlı değil.", "Google is not connected."))
        result = str(
            await calendar_control(action="list", query="today")
            if item == "calendar"
            else await gmail_digest(hours=24, unread_only=True, important_only=False, max_results=10)
        )
        if result.startswith("Hata:"):
            raise StepFailed(result.removeprefix("Hata:").strip())
        return text("Takvim: ", "Calendar: ") + result if item == "calendar" else result

    async def _say(self, step: model.SayStep, values: dict[str, str]) -> str:
        words = _fill(step.text, values)
        await self._say_aloud(words)
        return words

    async def _notify(self, step: model.NotifyStep, values: dict[str, str]) -> str:
        words = _fill(step.text, values)
        bus.emit("automation.notification", message=words)
        return words

    async def _ask(self, step: model.AskStep, values: dict[str, str]) -> str:
        answer = await self._ask_model(_fill(step.prompt, values))
        await self._say_aloud(answer)
        return answer

    async def _open_app(self, step: model.OpenAppStep, _values: dict[str, str]) -> str:
        app = await asyncio.to_thread(apps.open_installed_app, step.name)
        return text(f"{app.name} açıldı.", f"Opened {app.name}.")

    async def _open_url(self, step: model.OpenUrlStep, _values: dict[str, str]) -> str:
        if not await open_in_browser(step.url):
            raise StepFailed(text("Tarayıcı açılamadı.", "The browser could not be opened."))
        return text(f"Sayfa açıldı: {step.url}", f"Opened the page: {step.url}")

    async def _volume(self, step: model.VolumeStep, _values: dict[str, str]) -> str:
        await asyncio.to_thread(system.set_volume, step.level)
        return text(f"Ses %{step.level}.", f"Volume {step.level}%.")

    async def _brightness(self, step: model.BrightnessStep, _values: dict[str, str]) -> str:
        await asyncio.to_thread(system.set_brightness, step.level)
        return text(f"Parlaklık %{step.level}.", f"Brightness {step.level}%.")

    async def _media(self, step: model.MediaStep, _values: dict[str, str]) -> str:
        await asyncio.to_thread(system.press_media_key, step.action)
        return text("Medya komutu gönderildi.", "Media command sent.")

    async def _layout(self, step: model.LayoutStep, _values: dict[str, str]) -> str:
        layout = await asyncio.to_thread(desktop_state.get_layout, step.name)
        if layout is None:
            raise StepFailed(text(f"'{step.name}' düzeni bulunamadı.", f"There is no layout named '{step.name}'."))
        moved, missing = await asyncio.to_thread(windows.apply_layout, layout)
        note = text(f" Açık olmayanlar: {', '.join(missing)}.", f" Not open: {', '.join(missing)}.") if missing else ""
        return text(f"{moved} pencere yerleştirildi.", f"Arranged {moved} windows.") + note

    async def _windows(self, step: model.WindowsStep, _values: dict[str, str]) -> str:
        if step.action == "tile":
            count = len(await asyncio.to_thread(windows.tile_windows, []))
        else:
            count = await asyncio.to_thread(windows.minimize_all)
        return text(f"{count} pencere düzenlendi.", f"Arranged {count} windows.")

    async def _tidy(self, step: model.TidyStep, _values: dict[str, str]) -> str:
        return await asyncio.to_thread(changes.tidy, step.folder, step.by)

    async def _power(self, step: model.PowerStep, _values: dict[str, str]) -> str:
        return await asyncio.to_thread(power.power, step.action, power.WARNING_SECONDS)

    async def _wait(self, step: model.WaitStep, _values: dict[str, str]) -> str:
        await asyncio.sleep(step.seconds)
        return text(f"{step.seconds} saniye beklendi.", f"Waited {step.seconds} seconds.")


def _fill(words: str, values: dict[str, str]) -> str:
    for name, value in values.items():
        words = words.replace(f"{{{name}}}", value)
    return words
