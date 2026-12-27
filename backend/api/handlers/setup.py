"""First-run setup, language, credentials, voices and offline speech models."""

from __future__ import annotations

import asyncio
import logging
import re
import traceback
from typing import Annotated, Any, Literal

import httpx
from pydantic import Field, SecretStr

from api.connection import manager
from api.protocol import Context, Payload, Request, RequestError, Router
from api.runtime import provider_snapshot
from config.settings import CONFIG_DIR, Settings
from core.bus import bus
from core.messages import msg, set_language
from core.speech_models import DownloadCancelled, SpeechModelError, SpeechModelStore
from providers.base import ProviderError
from providers.gemini_errors import classify_gemini_error
from providers.tts.windows_provider import WindowsTTS, list_voices

logger = logging.getLogger(__name__)

general_router = Router(error_type="settings.general.error")
credentials_router = Router(error_type="settings.credentials.error")
speech_router = Router(error_type="speech.error")

speech_models = SpeechModelStore(CONFIG_DIR / "models")


class GeneralUpdate(Request):
    language: Literal["tr", "en"] | None = None
    default_location: Annotated[str, Field(max_length=80)] | None = None
    default_country: Annotated[str, Field(max_length=2)] | None = None
    default_coordinates: Annotated[str, Field(max_length=20)] | None = None
    speaking_style: Literal["friendly", "formal", "playful"] | None = None
    ollama_model: Annotated[str, Field(max_length=100)] | None = None
    ollama_base_url: Annotated[str, Field(max_length=200)] | None = None
    windows_voice: Annotated[str, Field(max_length=300)] | None = None
    onboarding_completed: bool | None = None
    clipboard_history_enabled: bool | None = None
    screen_control_enabled: bool | None = None
    update_check_enabled: bool | None = None
    private_apps: Annotated[str, Field(max_length=1000)] | None = None
    spotify_client_id: Annotated[str, Field(max_length=64)] | None = None
    google_calendar_creds: Annotated[str, Field(max_length=1000)] | None = None


class CredentialUpdate(Request):
    name: Literal["gemini_api_key", "spotify_client_secret"]
    value: Annotated[SecretStr, Field(max_length=400)]


class SpeechModelRequest(Request):
    language: Literal["tr", "en"]


class VoicePreview(Request):
    voice_id: Annotated[str, Field(max_length=300)] = ""


class Empty(Payload):
    pass


def general_payload(settings: Settings) -> dict[str, Any]:
    return {
        "language": settings.language,
        "default_location": settings.default_location,
        "default_country": settings.default_country,
        "default_coordinates": settings.default_coordinates,
        "ollama_model": settings.ollama_model,
        "ollama_base_url": settings.ollama_base_url,
        "windows_voice": settings.windows_voice,
        "onboarding_completed": settings.onboarding_completed,
        "clipboard_history_enabled": settings.clipboard_history_enabled,
        "screen_control_enabled": settings.screen_control_enabled,
        "update_check_enabled": settings.update_check_enabled,
        "private_apps": settings.private_apps,
        "speaking_style": settings.speaking_style,
        "spotify_client_id": settings.spotify_client_id,
        "google_client_file": settings.google_calendar_creds,
    }


@general_router.on("settings.general.get")
async def get_general(context: Context, data: Request) -> None:
    await context.reply("settings.general.result", general=general_payload(Settings.load()))


@general_router.on("settings.general.update")
async def update_general(context: Context, data: GeneralUpdate) -> None:
    changes = data.model_dump(exclude={"request_id"}, exclude_none=True)
    if not changes:
        raise RequestError(msg("request.invalid"))
    if data.private_apps is not None:
        changes["private_apps"] = " ".join(data.private_apps.split())
    settings = await asyncio.to_thread(lambda: Settings.update_general_preferences(**changes))
    set_language(settings.language)
    bus.emit("settings.changed", settings=settings)
    await context.reply("settings.general.updated", general=general_payload(settings))
    # Looking for Ollama takes a moment; the next click must not wait for it.
    manager.spawn(_announce_providers(context, settings))


async def _announce_providers(context: Context, settings: Settings) -> None:
    """Labels and readiness depend on the language, voice and local model."""
    snapshot = await provider_snapshot(settings)
    if Settings.load() == settings:
        await context.broadcast("settings.providers.changed", **snapshot)


@credentials_router.on("settings.credentials.update")
async def update_credential(context: Context, data: CredentialUpdate) -> None:
    settings = await asyncio.to_thread(Settings.update_secret, data.name, data.value.get_secret_value())
    bus.emit("settings.changed", settings=settings)
    await context.reply("settings.credentials.updated", name=data.name, **await provider_snapshot(settings))


@credentials_router.on("settings.credentials.test")
async def test_credential(context: Context, data: CredentialUpdate) -> None:
    """Listing models proves the key without spending any usage quota."""
    key = data.value.get_secret_value().strip()
    if not key:
        raise RequestError(msg("settings.key_empty"))
    # Anything else cannot be sent as a header, so it is not a key.
    if not re.fullmatch(r"[!-~]+", key):
        raise RequestError(msg("ai.unauthorized"))
    try:
        await asyncio.wait_for(asyncio.to_thread(_list_one_model, key), timeout=20)
    except TimeoutError as exc:
        raise RequestError(msg("ai.unavailable")) from exc
    except Exception as exc:
        code = getattr(exc, "code", None)
        if not isinstance(code, int) and not isinstance(exc, httpx.TransportError):
            # The message of the error is left out: it could contain the key.
            trace = "".join(traceback.format_tb(exc.__traceback__))
            logger.error("Gemini key test broke: %s\n%s", type(exc).__name__, trace)
            raise RequestError(msg("settings.key_test_failed")) from None
        logger.warning("Gemini key test failed: %s %s", type(exc).__name__, code or "")
        # Google answers a malformed key with a plain 400.
        if code == 400:
            raise RequestError(msg("ai.unauthorized")) from exc
        raise RequestError(str(classify_gemini_error(exc))) from exc
    await context.reply("settings.credentials.tested", name=data.name, message=msg("settings.key_valid"))


def _list_one_model(key: str) -> None:
    from google import genai

    # Without a name the client is closed before the request is sent.
    with genai.Client(api_key=key) as client:
        next(iter(client.models.list(config={"page_size": 1})), None)


@speech_router.on("speech.options")
async def get_speech_options(context: Context, data: Request) -> None:
    await context.reply(
        "speech.options.result",
        voices=await asyncio.to_thread(list_voices),
        models=speech_models.list(),
    )


@speech_router.on("speech.voice.preview")
async def preview_voice(context: Context, data: VoicePreview) -> None:
    settings = Settings.load()
    text = {
        "tr": "Merhaba, ben Hoolo. Sana böyle sesleneceğim.",
        "en": "Hello, I am Hoolo. This is how I will sound.",
    }[settings.language]
    try:
        await WindowsTTS(voice_id=data.voice_id, language=settings.language).speak(text)
    except ProviderError as exc:
        raise RequestError(str(exc)) from exc
    await context.reply("speech.voice.previewed")


@speech_router.on("speech.model.download")
async def download_model(context: Context, data: SpeechModelRequest) -> None:
    manager.spawn(_download(context, data.language))


async def _download(context: Context, language: str) -> None:
    def report(received: int, total: int) -> None:
        manager.broadcast_threadsafe(
            {
                "type": "speech.model.progress",
                "payload": {"language": language, "percent": received * 100 // total},
            }
        )

    try:
        await asyncio.to_thread(speech_models.download, language, report)
    except DownloadCancelled:
        await context.reply("speech.model.cancelled", language=language, models=speech_models.list())
    except SpeechModelError as exc:
        await context.reply("speech.error", language=language, message=str(exc))
    except Exception:
        logger.exception("Ses modeli kurulamadı.")
        await context.reply("speech.error", language=language, message=msg("speech.download_failed"))
    else:
        settings = Settings.load()
        await context.reply("speech.model.ready", language=language, models=speech_models.list())
        await context.broadcast("settings.providers.changed", **await provider_snapshot(settings))


@speech_router.on("speech.model.cancel")
async def cancel_download(context: Context, data: SpeechModelRequest) -> None:
    speech_models.cancel(data.language)


@speech_router.on("speech.model.delete")
async def delete_model(context: Context, data: SpeechModelRequest) -> None:
    await asyncio.to_thread(speech_models.delete, data.language)
    await context.reply("speech.model.deleted", language=data.language, models=speech_models.list())
    await context.broadcast("settings.providers.changed", **await provider_snapshot(Settings.load()))


router = Router().include(general_router, credentials_router, speech_router)
