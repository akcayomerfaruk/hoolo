"""Provider, voice, alarm and privacy settings."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal

import actions as tool_registry
from actions.gmail import GMAIL
from actions.google_calendar import CALENDAR
from api.connection import manager
from api.protocol import Context, Payload, Request, RequestError, Router
from api.runtime import provider_snapshot
from config.provider_status import look_for_ollama
from config.settings import CONFIG_DIR, Settings
from core.bus import bus
from core.google_auth import GoogleUnavailable, build_service
from core.messages import msg
from core.secret_store import delete_secret
from core.spotify_auth import begin_spotify_authorization

logger = logging.getLogger(__name__)

providers_router = Router(error_type="settings.providers.error")
security_router = Router(error_type="settings.security.error")
spotify_router = Router(error_type="spotify.auth.error")
connections_router = Router(error_type="connections.error")


class ProviderSelections(Payload):
    llm: str
    stt: str
    tts: str


class ProviderQuery(Request):
    # Look for Ollama again instead of using the last answer.
    look: bool = False


class ProviderUpdate(Request):
    selections: ProviderSelections


class ModelOrder(Request):
    primary: str
    fallbacks: list[str]


class LiveModelOrder(ModelOrder):
    auto_fallback: bool


class AlarmPreferences(Request):
    sound_enabled: bool
    snooze_minutes: int


class SecurityUpdate(Request):
    screen_capture_policy: Literal["ask", "deny"]


class SpotifyStart(Request):
    force_dialog: bool = False


@providers_router.on("settings.providers.get")
async def get_providers(context: Context, data: ProviderQuery) -> None:
    # Looking for Ollama takes a moment; the chat must open meanwhile.
    manager.spawn(_send_providers(context, data.look))


async def _send_providers(context: Context, look: bool) -> None:
    settings = Settings.load()
    if look:
        await look_for_ollama(settings)
    snapshot = await provider_snapshot(settings)
    while (current := Settings.load()) != settings:
        # Something was changed while looking, so this answer would already be old.
        settings = current
        snapshot = await provider_snapshot(settings)
    await context.reply("settings.providers.result", **snapshot)


@providers_router.on("settings.providers.update")
async def update_providers(context: Context, data: ProviderUpdate) -> None:
    selections = data.selections.model_dump()
    saved = Settings.load()
    if data.selections.llm == "ollama" and saved.llm_provider != "ollama":
        # It may have been started or closed since the last look.
        await look_for_ollama(saved)
    current = await provider_snapshot(saved)
    for kind, selected in selections.items():
        if selected == current["configured"][kind]:
            continue
        option = next((item for item in current["groups"][kind] if item["id"] == selected), None)
        if option is None or not option["can_select"]:
            raise RequestError(msg("provider.not_ready", provider=selected))
    settings = await asyncio.to_thread(
        Settings.update_provider_preferences,
        {f"{kind}_provider": selected for kind, selected in selections.items()},
    )
    bus.emit("settings.changed", settings=settings)
    await context.reply("settings.providers.updated", **await provider_snapshot(settings))


@providers_router.on("settings.gemini_models.update")
async def update_models(context: Context, data: ModelOrder) -> None:
    settings = await asyncio.to_thread(
        Settings.update_gemini_models,
        primary=data.primary,
        fallbacks=data.fallbacks,
    )
    bus.emit("gemini.models.update", updated_settings=settings)
    await context.reply("settings.gemini_models.updated", **await provider_snapshot(settings))


@providers_router.on("settings.gemini_live.update")
async def update_live_models(context: Context, data: LiveModelOrder) -> None:
    settings = await asyncio.to_thread(
        Settings.update_gemini_live_preferences,
        primary=data.primary,
        fallbacks=data.fallbacks,
        auto_fallback=data.auto_fallback,
    )
    await context.reply("settings.gemini_live.updated", **await provider_snapshot(settings))


@providers_router.on("settings.alarm.update")
async def update_alarm(context: Context, data: AlarmPreferences) -> None:
    settings = await asyncio.to_thread(
        Settings.update_alarm_preferences,
        sound_enabled=data.sound_enabled,
        snooze_minutes=data.snooze_minutes,
    )
    await context.reply("settings.alarm.updated", **await provider_snapshot(settings))


def _security_payload(settings: Settings) -> dict[str, Any]:
    return {
        "screen_capture_policy": settings.screen_capture_policy,
        "approval_required_for": sorted(tool_registry.APPROVAL_REQUIRED_RISKS),
        "tools": tool_registry.get_tool_catalog(),
    }


@security_router.on("settings.security.get")
async def get_security(context: Context, data: Request) -> None:
    await context.reply("settings.security.result", **_security_payload(Settings.load()))


@security_router.on("settings.security.update")
async def update_security(context: Context, data: SecurityUpdate) -> None:
    settings = await asyncio.to_thread(
        Settings.update_security_preferences,
        screen_capture_policy=data.screen_capture_policy,
    )
    await context.reply("settings.security.updated", **_security_payload(settings))


@spotify_router.on("spotify.auth.start")
async def start_spotify(context: Context, data: SpotifyStart) -> None:
    try:
        url = await asyncio.to_thread(
            begin_spotify_authorization,
            Settings.load(),
            show_dialog=data.force_dialog,
        )
    except Exception as exc:
        logger.exception("Spotify yetkilendirmesi başlatılamadı.")
        raise RequestError(msg("spotify.start_failed")) from exc
    await context.reply("spotify.auth.url", url=url)


CONNECTIONS = {
    "calendar": (CALENDAR.secret_name, CALENDAR.legacy_file),
    "gmail": (GMAIL.secret_name, GMAIL.legacy_file),
    "spotify": ("spotify-oauth-token", "spotify_token.json"),
}


class GoogleService(Request):
    service: Literal["calendar", "gmail"]


class ConnectionTarget(Request):
    service: Literal["calendar", "gmail", "spotify"]


@connections_router.on("connections.google.start")
async def start_google(context: Context, data: GoogleService) -> None:
    manager.spawn(_connect_google(context, data.service))


async def _connect_google(context: Context, service: str) -> None:
    settings = Settings.load()
    access = CALENDAR if service == "calendar" else GMAIL
    try:
        await asyncio.to_thread(build_service, access, settings.google_calendar_creds)
    except GoogleUnavailable as exc:
        await context.reply("connections.error", message=str(exc))
    except Exception:
        logger.exception("Google hesabı bağlanamadı.")
        await context.reply("connections.error", message=msg("google.failed"))
    else:
        await context.reply("connections.updated", **await provider_snapshot(settings))


@connections_router.on("connections.remove")
async def remove_connection(context: Context, data: ConnectionTarget) -> None:
    secret_name, legacy_file = CONNECTIONS[data.service]
    await asyncio.to_thread(delete_secret, secret_name)
    (CONFIG_DIR / legacy_file).unlink(missing_ok=True)
    await context.reply("connections.updated", **await provider_snapshot(Settings.load()))


router = Router().include(providers_router, security_router, spotify_router, connections_router)
