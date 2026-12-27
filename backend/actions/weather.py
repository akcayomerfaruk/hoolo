"""Current weather and a three-day forecast from wttr.in (free, no account)."""

from __future__ import annotations

import datetime as dt
from typing import Any
from urllib.parse import quote

import httpx

from actions import tool
from config.settings import Settings
from core.messages import current_language, text

WEATHER_URL = "https://wttr.in"
_DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
_DAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


class WeatherUnavailable(RuntimeError):
    pass


async def fetch_weather(
    location: str, coordinates: str = "", *, client: httpx.AsyncClient | None = None
) -> dict[str, Any]:
    """With coordinates the weather is never that of another place with the same name."""
    owned = client or httpx.AsyncClient(timeout=10, headers={"User-Agent": "Hoolo/1.0"})
    try:
        response = await owned.get(
            f"{WEATHER_URL}/{quote(coordinates or location.strip(), safe=',')}",
            params={"format": "j1", "lang": current_language()},
        )
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise WeatherUnavailable(
            text(
                f"Hava durumu alınamadı ({location}). Bir süre sonra yeniden dene.",
                f"The weather could not be loaded ({location}). Try again later.",
            )
        ) from exc
    finally:
        if client is None:
            await owned.aclose()
    if not isinstance(data, dict) or not data.get("current_condition"):
        raise WeatherUnavailable(text(f"'{location}' için hava durumu bulunamadı.", f"No weather for '{location}'."))
    return data


def _first_value(items: Any, default: str = "") -> str:
    first = items[0] if isinstance(items, list) and items else {}
    return str(first.get("value", default)) if isinstance(first, dict) else default


def describe_current(data: dict[str, Any], location: str, *, is_exact: bool = False) -> str:
    """The service names the nearest station, unless the user picked the place from the list."""
    current = data["current_condition"][0]
    areas = data.get("nearest_area") or [{}]
    area = location if is_exact else _first_value(areas[0].get("areaName"), location)
    english = _first_value(current.get("weatherDesc"), text("bilinmiyor", "unknown"))
    sky = (_first_value(current.get("lang_tr")) if current_language() == "tr" else "") or english
    temperature, humidity = current.get("temp_C", "?"), current.get("humidity", "?")
    feels = current.get("FeelsLikeC", temperature)
    return text(
        f"{area}: {temperature}°C (hissedilen {feels}°C), {sky.lower()}, nem %{humidity}",
        f"{area}: {temperature}°C (feels like {feels}°C), {sky.lower()}, humidity {humidity}%",
    )


def _number(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def overview(data: dict[str, Any]) -> dict[str, Any]:
    """The same as numbers, for the home page. `code` is the kind of weather."""
    current = data["current_condition"][0]
    english = _first_value(current.get("weatherDesc"))
    days = []
    for day in (data.get("weather") or [])[:3]:
        hours = day.get("hourly") or []
        # The middle of the day says more about it than the night.
        noon = hours[len(hours) // 2] if hours else {}
        days.append(
            {
                "date": str(day.get("date", "")),
                "low": _number(day.get("mintempC")),
                "high": _number(day.get("maxtempC")),
                "rain": max((_number(hour.get("chanceofrain")) or 0 for hour in hours), default=0),
                "code": _number(noon.get("weatherCode")),
            }
        )
    return {
        "temperature": _number(current.get("temp_C")),
        "feels_like": _number(current.get("FeelsLikeC")),
        "sky": (_first_value(current.get("lang_tr")) if current_language() == "tr" else "") or english,
        "code": _number(current.get("weatherCode")),
        "days": days,
    }


def describe_forecast(data: dict[str, Any]) -> str:
    lines = []
    for day in (data.get("weather") or [])[:3]:
        try:
            date = dt.date.fromisoformat(str(day.get("date")))
        except ValueError:
            continue
        rain = max((int(hour.get("chanceofrain") or 0) for hour in day.get("hourly") or []), default=0)
        lines.append(
            f"{text(_DAYS[date.weekday()], _DAYS_EN[date.weekday()])} {date:%d.%m}: "
            f"{day.get('mintempC', '?')}–{day.get('maxtempC', '?')}°C, "
            + text(f"yağış olasılığı %{rain}", f"chance of rain {rain}%")
        )
    return "\n".join(lines)


@tool(
    description="Hava durumunu ve üç günlük tahmini söyler. Şehir belirtilmezse varsayılan konum kullanılır.",
    parameters={
        "location": {"type": "STRING", "description": "Şehir adı (isteğe bağlı)"},
        "forecast": {"type": "BOOLEAN", "description": "Önümüzdeki günler sorulduğunda true"},
    },
    risk="read",
    timeout_seconds=15,
)
async def get_weather(location: str = "", forecast: bool = False) -> str:
    place, coordinates = location.strip(), ""
    if not place:
        settings = Settings.load()
        place, coordinates = settings.default_location, settings.default_coordinates
    if not place:
        return (
            "Kullanıcı şehrini henüz seçmemiş. Hangi şehrin havasını istediğini sor; "
            "Ayarlar > Genel bölümünden şehrini bir kez seçerse bir daha sormayacağını da söyle."
        )
    try:
        data = await fetch_weather(place, coordinates)
    except WeatherUnavailable as exc:
        return f"Hata: {exc}"
    current = describe_current(data, place, is_exact=bool(coordinates))
    return f"{current}\n{describe_forecast(data)}" if forecast else current
