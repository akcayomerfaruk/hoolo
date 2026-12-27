"""Reads and controls Spotify playback through the user's own connection."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable
from typing import Any

from actions import ToolRisk, tool
from config.settings import Settings
from core.spotify_auth import create_spotify_client

logger = logging.getLogger(__name__)

VOLUME_STEP = 10


class SpotifyFailure(Exception):
    """A failure whose text can be told to the user."""


def _spotify_risk(args: dict[str, Any]) -> ToolRisk:
    return "read" if str(args.get("action", "play")).casefold().strip() == "status" else "open"


def _explain(exc: Exception, operation: str) -> str:
    status = getattr(exc, "http_status", None)
    if status == 401:
        return "Spotify yetkilendirmesinin süresi dolmuş. Ayarlardan Spotify hesabını yeniden bağla."
    if status == 403:
        return "Spotify hesabı veya OAuth izinleri bu işlem için yeterli değil. Oynatma kontrolü Premium gerektirir."
    if status == 429:
        return "Spotify istek sınırına ulaşıldı. Bir süre sonra tekrar dene."
    return f"Spotify {operation} işlemi tamamlanamadı. Bağlantıyı ve hesap izinlerini kontrol et."


def _call(operation: str, function: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    try:
        return function(*args, **kwargs)
    except Exception as exc:
        logger.info("Spotify isteği başarısız: %s (%s)", operation, type(exc).__name__)
        raise SpotifyFailure(_explain(exc, operation)) from exc


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _artist(track: dict[str, Any]) -> str:
    artists = track.get("artists")
    first = _dict(artists[0]) if isinstance(artists, list) and artists else {}
    return str(first.get("name", "Bilinmeyen sanatçı"))


def _status(client: Any) -> str:
    playback = _dict(_call("durum okuma", client.current_playback))
    if not playback:
        return "Spotify bağlantısı doğrulandı; şu anda aktif oynatma yok."
    track, device = _dict(playback.get("item")), _dict(playback.get("device"))
    volume = device.get("volume_percent")
    volume_text = f", ses %{max(0, min(volume, 100))}" if isinstance(volume, int) else ""
    state = "çalıyor" if playback.get("is_playing") else "duraklatıldı"
    return (
        f"Spotify bağlantısı doğrulandı: {_artist(track)} - {track.get('name', 'Bilinmeyen parça')} "
        f"({state}, {device.get('type', 'Bilinmeyen cihaz')}{volume_text})."
    )


def _play(client: Any, query: str) -> str:
    if not query.strip():
        _call("oynatma", client.start_playback)
        return "Müzik çalmaya devam ediyor."
    found = _dict(_call("arama", client.search, q=query, limit=1, type="track"))
    tracks = _dict(found.get("tracks")).get("items") or []
    if not tracks:
        return f"Spotify'da '{query}' için parça bulunamadı."
    track = _dict(tracks[0])
    label = f"{_artist(track)} - {track.get('name')}"
    try:
        client.start_playback(uris=[track.get("uri")])
    except Exception as exc:
        uri = str(track.get("uri", ""))
        if getattr(exc, "http_status", None) == 404 and uri.startswith("spotify:track:"):
            os.startfile(uri)  # noqa: S606 - a validated Spotify link opens the Spotify app
            return f"Aktif Spotify cihazı bulunamadı; uygulamada açılıyor: {label}"
        raise SpotifyFailure(_explain(exc, "oynatma")) from exc
    return f"Çalınıyor: {label}"


def _change_volume(client: Any, change: int) -> str:
    device = _dict(_dict(_call("durum okuma", client.current_playback)).get("device"))
    current = device.get("volume_percent")
    volume = max(0, min(100, (current if isinstance(current, int) else 50) + change))
    _call("ses ayarlama", client.volume, volume)
    return f"Spotify sesi: %{volume}"


def _control(query: str, action: str, settings: Settings) -> str:
    simple = {
        "pause": ("duraklatma", "pause_playback", "Müzik duraklatıldı."),
        "next": ("sonraki parçaya geçme", "next_track", "Sonraki parçaya geçildi."),
        "previous": ("önceki parçaya geçme", "previous_track", "Önceki parçaya geçildi."),
    }
    try:
        client = create_spotify_client(settings)
        if action == "status":
            return _status(client)
        if action == "play":
            return _play(client, query)
        if action in simple:
            operation, method, result = simple[action]
            _call(operation, getattr(client, method))
            return result
        if action in {"volume_up", "volume_down"}:
            return _change_volume(client, VOLUME_STEP if action == "volume_up" else -VOLUME_STEP)
        return "Hata: Geçersiz işlem."
    except SpotifyFailure as exc:
        return str(exc)
    except RuntimeError as exc:
        return f"Spotify kullanıma hazır değil: {exc}"


@tool(
    description=(
        "Yalnızca Spotify isteklerinde mevcut oynatma durumunu okur veya Spotify oynatmasını denetler. "
        "YouTube isteklerinde kullanılmaz."
    ),
    parameters={
        "query": {"type": "STRING", "description": "Şarkı veya sanatçı adı"},
        "action": {
            "type": "STRING",
            "enum": ["status", "play", "pause", "next", "previous", "volume_up", "volume_down"],
        },
    },
    requires_config=["spotify_client_id", "spotify_client_secret"],
    risk=_spotify_risk,
    declared_risks=["read", "open"],
    timeout_seconds=20,
)
async def spotify_control(query: str = "", action: str = "play") -> str:
    return await asyncio.to_thread(_control, query, action.lower().strip(), Settings.load())
