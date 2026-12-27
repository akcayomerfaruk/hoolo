"""What an automation can react to and what it can do.

The list of steps is closed on purpose: an automation runs unattended, so it can
never run commands, send messages, delete files or do anything not listed here.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator

from core.messages import text
from core.security import validate_external_url

ShortText = Annotated[str, Field(min_length=1, max_length=200)]


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ── Triggers ───────────────────────────────────────────────────────────────


class ScheduleTrigger(_Part):
    kind: Literal["schedule"]
    time: Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
    days: Annotated[list[Annotated[int, Field(ge=0, le=6)]], Field(min_length=1, max_length=7)]

    @field_validator("days")
    @classmethod
    def _unique(cls, value: list[int]) -> list[int]:
        return sorted(set(value))


class OnceTrigger(_Part):
    kind: Literal["once"]
    at: str

    @field_validator("at")
    @classmethod
    def _to_utc(cls, value: str) -> str:
        try:
            moment = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(
                text("Tarih 2026-08-09T14:00 biçiminde olmalı.", "The time must look like 2026-08-09T14:00.")
            ) from exc
        return moment.astimezone(dt.UTC).isoformat(timespec="seconds")


class IntervalTrigger(_Part):
    kind: Literal["interval"]
    minutes: Annotated[int, Field(ge=5, le=1440)]


class StartupTrigger(_Part):
    kind: Literal["startup"]


class BatteryTrigger(_Part):
    kind: Literal["battery"]
    below: Annotated[int, Field(ge=5, le=95)]


class AppTrigger(_Part):
    kind: Literal["app"]
    name: Annotated[str, Field(min_length=2, max_length=100)]


class FolderTrigger(_Part):
    kind: Literal["folder"]
    path: Annotated[str, Field(min_length=1, max_length=500)]
    extensions: Annotated[list[Annotated[str, Field(pattern=r"^\.?\w{1,10}$")]], Field(max_length=20)] = []


class AlarmTrigger(_Part):
    kind: Literal["alarm"]


class ManualTrigger(_Part):
    kind: Literal["manual"]


Trigger = Annotated[
    ScheduleTrigger
    | OnceTrigger
    | IntervalTrigger
    | StartupTrigger
    | BatteryTrigger
    | AppTrigger
    | FolderTrigger
    | AlarmTrigger
    | ManualTrigger,
    Field(discriminator="kind"),
]


# ── Steps ──────────────────────────────────────────────────────────────────

BriefingItem = Literal["greeting", "time", "weather", "calendar", "gmail", "todos", "news"]


class BriefingStep(_Part):
    kind: Literal["briefing"]
    items: Annotated[list[BriefingItem], Field(min_length=1, max_length=7)]


class SayStep(_Part):
    kind: Literal["say"]
    text: Annotated[str, Field(min_length=1, max_length=500)]


class NotifyStep(_Part):
    kind: Literal["notify"]
    text: ShortText


class OpenAppStep(_Part):
    kind: Literal["open_app"]
    name: ShortText


class OpenUrlStep(_Part):
    kind: Literal["open_url"]
    url: Annotated[str, Field(min_length=3, max_length=2000)]

    @field_validator("url")
    @classmethod
    def _public_address(cls, value: str) -> str:
        valid, reason, url = validate_external_url(value)
        if not valid:
            raise ValueError(reason)
        return url


class VolumeStep(_Part):
    kind: Literal["volume"]
    level: Annotated[int, Field(ge=0, le=100)]


class BrightnessStep(_Part):
    kind: Literal["brightness"]
    level: Annotated[int, Field(ge=5, le=100)]


class MediaStep(_Part):
    kind: Literal["media"]
    action: Literal["play_pause", "next", "previous", "stop"]


class LayoutStep(_Part):
    kind: Literal["layout"]
    name: ShortText


class WindowsStep(_Part):
    kind: Literal["windows"]
    action: Literal["tile", "minimize_all"]


class TidyStep(_Part):
    kind: Literal["tidy"]
    folder: Annotated[str, Field(min_length=1, max_length=500)]
    by: Literal["type", "month"] = "type"


class PowerStep(_Part):
    kind: Literal["power"]
    action: Literal["lock", "sleep", "shutdown", "restart"]


class AskStep(_Part):
    kind: Literal["ask"]
    prompt: Annotated[str, Field(min_length=3, max_length=2000)]


class WaitStep(_Part):
    kind: Literal["wait"]
    seconds: Annotated[int, Field(ge=1, le=600)]


Step = Annotated[
    BriefingStep
    | SayStep
    | NotifyStep
    | OpenAppStep
    | OpenUrlStep
    | VolumeStep
    | BrightnessStep
    | MediaStep
    | LayoutStep
    | WindowsStep
    | TidyStep
    | PowerStep
    | AskStep
    | WaitStep,
    Field(discriminator="kind"),
]


class AutomationDraft(_Part):
    """What the user or the assistant fills in; ids and dates are added on saving."""

    title: Annotated[str, Field(min_length=1, max_length=80)]
    trigger: Trigger
    steps: Annotated[list[Step], Field(min_length=1, max_length=12)]
    enabled: bool = True

    @field_validator("steps")
    @classmethod
    def _power_comes_last(cls, value: list[Any]) -> list[Any]:
        if any(isinstance(step, PowerStep) and step.action != "lock" for step in value[:-1]):
            raise ValueError(
                text(
                    "Uyku, kapatma ve yeniden başlatma yalnızca son adım olabilir.",
                    "Sleep, shut down and restart can only be the last step.",
                )
            )
        return value


draft_adapter: TypeAdapter[AutomationDraft] = TypeAdapter(AutomationDraft)


# ── Descriptions shown before saving ───────────────────────────────────────

_DAYS_TR = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")
_DAYS_EN = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_BRIEFING = {
    "greeting": ("günaydın mesajı", "greeting"),
    "time": ("saat ve tarih", "time and date"),
    "weather": ("hava durumu", "weather"),
    "calendar": ("bugünkü takvim", "today's calendar"),
    "gmail": ("e-posta özeti", "e-mail summary"),
    "todos": ("yapılacaklar", "to-dos"),
    "news": ("teknoloji gündemi", "technology news"),
}


def describe_trigger(trigger: Any) -> str:
    match trigger:
        case ScheduleTrigger(time=time, days=days):
            if len(days) == 7:
                return text(f"Her gün {time}", f"Every day at {time}")
            if days == [0, 1, 2, 3, 4]:
                return text(f"Hafta içi her gün {time}", f"Weekdays at {time}")
            if days == [5, 6]:
                return text(f"Hafta sonu {time}", f"Weekends at {time}")
            names = text(", ".join(_DAYS_TR[day] for day in days), ", ".join(_DAYS_EN[day] for day in days))
            return f"{names} {time}"
        case OnceTrigger(at=at):
            local = dt.datetime.fromisoformat(at).astimezone()
            return text(f"Bir kez, {local:%d.%m.%Y %H:%M}", f"Once, {local:%Y-%m-%d %H:%M}")
        case IntervalTrigger(minutes=minutes):
            return text(f"{minutes} dakikada bir", f"Every {minutes} minutes")
        case BatteryTrigger(below=below):
            return text(f"Pil %{below} altına düşünce", f"When the battery drops below {below}%")
        case AppTrigger(name=name):
            return text(f"{name} açılınca", f"When {name} opens")
        case FolderTrigger(path=path):
            return text(f"{path} klasörüne dosya gelince", f"When a file arrives in {path}")
        case StartupTrigger():
            return text("Hoolo açılınca", "When Hoolo starts")
        case AlarmTrigger():
            return text("Hoolo alarmı kapatılınca", "When a Hoolo alarm is dismissed")
    return text("Elle başlatılınca", "When started by hand")


def describe_step(step: Any) -> str:
    match step:
        case BriefingStep(items=items):
            names = ", ".join(text(*_BRIEFING[item]) for item in items)
            return text(f"Özet anlat: {names}", f"Give a briefing: {names}")
        case SayStep(text=words):
            return text(f"Söyle: {words}", f"Say: {words}")
        case NotifyStep(text=words):
            return text(f"Bildirim göster: {words}", f"Show a notification: {words}")
        case OpenAppStep(name=name):
            return text(f"{name} uygulamasını aç", f"Open {name}")
        case OpenUrlStep(url=url):
            return text(f"Web sayfasını aç: {url}", f"Open the web page: {url}")
        case VolumeStep(level=level):
            return text(f"Sesi %{level} yap", f"Set the volume to {level}%")
        case BrightnessStep(level=level):
            return text(f"Parlaklığı %{level} yap", f"Set the brightness to {level}%")
        case MediaStep(action=action):
            commands = {
                "play_pause": ("Müziği başlat veya duraklat", "Play or pause music"),
                "next": ("Sonraki parçaya geç", "Skip to the next track"),
                "previous": ("Önceki parçaya dön", "Go back to the previous track"),
                "stop": ("Müziği durdur", "Stop the music"),
            }
            return text(*commands[action])
        case LayoutStep(name=name):
            return text(f"'{name}' pencere düzenini uygula", f"Apply the window layout '{name}'")
        case WindowsStep(action=action):
            if action == "tile":
                return text("Pencereleri yan yana diz", "Tile the open windows")
            return text("Tüm pencereleri küçült", "Minimize all windows")
        case TidyStep(folder=folder, by=by):
            how = text("aya", "month") if by == "month" else text("türe", "type")
            return text(f"{folder} klasörünü {how} göre düzenle", f"Tidy {folder} by {how}")
        case PowerStep(action=power):
            warnings = {
                "lock": ("Bilgisayarı kilitle", "Lock the computer"),
                "sleep": ("Bilgisayarı uyut", "Put the computer to sleep"),
                "shutdown": ("Bilgisayarı kapat (60 saniye önce uyarır)", "Shut down (warns 60 seconds before)"),
                "restart": ("Yeniden başlat (60 saniye önce uyarır)", "Restart (warns 60 seconds before)"),
            }
            return text(*warnings[power])
        case AskStep(prompt=prompt):
            return text(f"Hoolo'ya sor: {prompt[:120]}", f"Ask Hoolo: {prompt[:120]}")
        case WaitStep(seconds=seconds):
            return text(f"{seconds} saniye bekle", f"Wait {seconds} seconds")
    return ""


def describe(draft: AutomationDraft) -> str:
    steps = "\n".join(f"{number}. {describe_step(step)}" for number, step in enumerate(draft.steps, start=1))
    return f"{draft.title}\n{describe_trigger(draft.trigger)}\n{steps}"


def explain_validation(error: Exception) -> str:
    """One readable sentence out of a pydantic error."""
    details = getattr(error, "errors", None)
    if not callable(details):
        return str(error)
    first = details()[0]
    message = str(first.get("msg", "")).removeprefix("Value error, ")
    where = " → ".join(str(part) for part in first.get("loc", ()))
    if first.get("type") == "value_error":
        return message
    return text(f"Otomasyon bilgisi geçersiz ({where}).", f"The automation is not valid ({where}).")
