"""The home page: weather, calendar and the player."""

from __future__ import annotations

import asyncio
import io
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image

from actions import weather
from actions.google_calendar import upcoming_events
from api.handlers import home
from desktop import media

DATA: dict[str, Any] = {
    "current_condition": [
        {
            "temp_C": "12",
            "FeelsLikeC": "10",
            "weatherCode": "116",
            "weatherDesc": [{"value": "Partly cloudy"}],
            "lang_tr": [{"value": "Parçalı bulutlu"}],
        }
    ],
    "weather": [
        {
            "date": "2026-12-26",
            "mintempC": "7",
            "maxtempC": "14",
            "hourly": [
                {"chanceofrain": "10", "weatherCode": "113"},
                {"chanceofrain": "80", "weatherCode": "296"},
                {"chanceofrain": "x", "weatherCode": "113"},
            ],
        },
        {"date": "2026-12-27"},
    ],
}


def test_the_weather_as_numbers() -> None:
    found = weather.overview(DATA)
    assert (found["temperature"], found["feels_like"], found["sky"], found["code"]) == (12, 10, "Parçalı bulutlu", 116)
    assert found["days"][0] == {"date": "2026-12-26", "low": 7, "high": 14, "rain": 80, "code": 296}
    assert found["days"][1]["low"] is None and found["days"][1]["code"] is None


def test_the_weather_service_is_not_asked_every_time(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[str, str]] = []

    async def fetch(location: str, coordinates: str) -> dict[str, Any]:
        asked.append((location, coordinates))
        return DATA

    monkeypatch.setattr(home, "fetch_weather", fetch)
    memory = home._WeatherMemory()

    async def look() -> None:
        await memory.get("Ankara", "39.9,32.8", again=False)
        await memory.get("Ankara", "39.9,32.8", again=False)
        await memory.get("Kadıköy", "40.9,29.0", again=False)
        await memory.get("Kadıköy", "40.9,29.0", again=True)

    asyncio.run(look())
    assert asked == [("Ankara", "39.9,32.8"), ("Kadıköy", "40.9,29.0"), ("Kadıköy", "40.9,29.0")]


def test_the_next_events() -> None:
    items = [
        {"summary": "Toplantı", "start": {"dateTime": "2026-12-26T14:00:00+03:00"}},
        {"start": {"date": "2026-12-27"}},
    ]
    service = SimpleNamespace(
        events=lambda: SimpleNamespace(
            list=lambda **_query: SimpleNamespace(execute=lambda: {"items": items}),
        )
    )
    assert upcoming_events(service) == [
        {"title": "Toplantı", "start": "2026-12-26T14:00:00+03:00", "all_day": False},
        {"title": "Başlıksız etkinlik", "start": "2026-12-27", "all_day": True},
    ]


def player(title: str = "Yağmur", app: str = "Spotify.exe", accepts: bool = True) -> Any:
    pressed: list[str] = []

    def command(name: str) -> Any:
        async def run() -> bool:
            pressed.append(name)
            return accepts

        return run

    async def details() -> Any:
        return SimpleNamespace(title=title, artist="Biri", album_title="Bir", thumbnail=None)

    return SimpleNamespace(
        pressed=pressed,
        source_app_user_model_id=app,
        try_get_media_properties_async=details,
        get_playback_info=lambda: SimpleNamespace(
            playback_status=4, controls=SimpleNamespace(is_next_enabled=True, is_previous_enabled=False)
        ),
        try_toggle_play_pause_async=command("play_pause"),
        try_skip_next_async=command("next"),
        try_skip_previous_async=command("previous"),
        try_stop_async=command("stop"),
    )


def test_what_is_playing(monkeypatch: pytest.MonkeyPatch) -> None:
    current = player()

    async def session() -> Any:
        return current

    monkeypatch.setattr(media, "_session", session)
    track = asyncio.run(media.now_playing())
    assert track is not None
    assert (track["title"], track["artist"], track["app"], track["playing"]) == ("Yağmur", "Biri", "Spotify", True)
    assert track["can_next"] and not track["can_previous"] and track["picture"] is None
    assert "picture" not in (asyncio.run(media.now_playing("", track["key"])) or {})
    # A page of a private program is not shown here either.
    assert asyncio.run(media.now_playing("KeePass, yagmur")) is None

    async def silence() -> Any:
        return None

    monkeypatch.setattr(media, "_session", silence)
    assert asyncio.run(media.now_playing()) is None


def test_the_player_is_asked_before_the_media_key(monkeypatch: pytest.MonkeyPatch) -> None:
    keys: list[str] = []
    monkeypatch.setattr(media, "press_media_key", keys.append)
    willing, stubborn = player(), player(accepts=False)
    for current in (willing, stubborn):

        async def session(current: Any = current) -> Any:
            return current

        monkeypatch.setattr(media, "_session", session)
        asyncio.run(media.control("next"))
    assert willing.pressed == stubborn.pressed == ["next"] and keys == ["next"]


def test_names_and_covers() -> None:
    assert media.app_label("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify") == "Spotify"
    assert media.app_label("com.omerfaruk.hoolo") == "Hoolo"
    assert media.app_label("msedge.exe") == "Edge" and media.app_label("308046B0AF4A39CB") == ""
    buffer = io.BytesIO()
    Image.new("RGBA", (800, 400), "red").save(buffer, format="PNG")
    assert media._shrink(buffer.getvalue()).startswith("data:image/jpeg;base64,")
