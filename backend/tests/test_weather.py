"""The weather of the chosen city, and what happens before one is chosen."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from unittest.mock import patch

import httpx
import pytest

from actions.weather import describe_forecast, fetch_weather, get_weather
from config.settings import Settings
from core.messages import set_language

ANSWER = {
    "current_condition": [{"temp_C": "9", "FeelsLikeC": "7", "humidity": "60", "weatherDesc": [{"value": "Sunny"}]}],
    "nearest_area": [{"areaName": [{"value": "Kizil Toprak"}]}],
    "weather": [{"date": "2026-12-25", "mintempC": "4", "maxtempC": "11", "hourly": [{"chanceofrain": "30"}]}],
}


@pytest.fixture(autouse=True)
def turkish() -> Iterator[None]:
    set_language("tr")
    yield
    set_language("tr")


def test_the_position_is_asked_for_and_the_chosen_name_is_said() -> None:
    asked: list[str] = []

    async def answer(location: str, coordinates: str = "") -> dict[str, object]:
        asked.append(coordinates or location)
        return ANSWER

    chosen = Settings(default_location="Kadıköy", default_coordinates="40.98,29.08")
    with patch("actions.weather.fetch_weather", answer), patch.object(Settings, "load", return_value=chosen):
        assert asyncio.run(get_weather()).startswith("Kadıköy: 9°C")
        assert asyncio.run(get_weather("Londra")).startswith("Kizil Toprak: 9°C")
    assert asked == ["40.98,29.08", "Londra"]


def test_without_a_city_the_assistant_asks_instead_of_guessing() -> None:
    with patch("actions.weather.fetch_weather") as fetch, patch.object(Settings, "load", return_value=Settings()):
        assert "Hangi şehrin" in asyncio.run(get_weather())
    fetch.assert_not_called()


def test_the_address_holds_only_the_place() -> None:
    paths: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.raw_path.decode())
        return httpx.Response(200, json=ANSWER)

    async def ask() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
            await fetch_weather("Kadıköy", "40.98,29.08", client=client)
            await fetch_weather("Kadıköy/../x?y", client=client)

    asyncio.run(ask())
    assert paths[0] == "/40.98,29.08?format=j1&lang=tr"
    assert paths[1] == "/Kad%C4%B1k%C3%B6y%2F..%2Fx%3Fy?format=j1&lang=tr"


def test_the_forecast_speaks_the_language_of_the_user() -> None:
    assert describe_forecast(ANSWER) == "Cuma 25.12: 4–11°C, yağış olasılığı %30"
    set_language("en")
    assert describe_forecast(ANSWER) == "Friday 25.12: 4–11°C, chance of rain 30%"
