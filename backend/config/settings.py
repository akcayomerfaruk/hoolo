"""
config/settings.py — Tip güvenli uygulama ayarları.

Öncelik sırası: env var > api_keys.json > varsayılan değer
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from config.env_file import update_env_file
from core.messages import LANGUAGES, text
from core.runtime_paths import data_root, resource_root, source_root
from core.secret_store import (
    SecretStoreError,
    default_secret_store,
    delete_secret,
    migrate_env_secrets,
    migrate_file_secret,
    migrate_json_secrets,
    read_secret,
    write_secret,
)

# Geliştirmede proje .env dosyası kullanılır. Production'da kaynak değerleri yalnızca başlangıç
# fallback'i olur; kullanıcı değişiklikleri yazılabilir uygulama veri dizinine kaydedilir.
SOURCE_ENV_PATH = source_root() / ".env"
ENV_PATH = data_root() / ".env" if os.getenv("HOOLO_DATA_DIR") else SOURCE_ENV_PATH
load_dotenv(dotenv_path=SOURCE_ENV_PATH)
if ENV_PATH != SOURCE_ENV_PATH:
    load_dotenv(dotenv_path=ENV_PATH, override=True)

CONFIG_DIR = data_root()
CONFIG_FILE = CONFIG_DIR / "api_keys.json"
SECRET_FIELD_TARGETS = {
    "gemini_api_key": "gemini-api-key",
    "spotify_client_secret": "spotify-client-secret",
}
SECRET_ENV_TARGETS = {f"HOOLO_{field.upper()}": target for field, target in SECRET_FIELD_TARGETS.items()}
LEGACY_TOKEN_TARGETS = {
    "spotify-oauth-token": "spotify_token.json",
    "google-calendar-oauth-token": "google_token.json",
    "gmail-oauth-token": "gmail_token.json",
}

SELECTABLE_PROVIDERS = {
    "llm_provider": ("gemini_flash", "ollama"),
    "stt_provider": ("gemini", "vosk"),
    "tts_provider": ("windows", "edge_tts"),
}
SCREEN_CAPTURE_POLICIES = ("ask", "deny")
# Offered by earlier versions. An order saved with one of them predates the current models.
RETIRED_GEMINI_MODELS = {
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-3-flash",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2-flash",
    "gemini-2-flash-lite",
}
SPEAKING_STYLES = ("friendly", "formal", "playful")
GENERAL_PREFERENCES: dict[str, type] = {
    "language": str,
    "default_location": str,
    "default_country": str,
    "default_coordinates": str,
    "ollama_model": str,
    "ollama_base_url": str,
    "windows_voice": str,
    "onboarding_completed": bool,
    "clipboard_history_enabled": bool,
    "screen_control_enabled": bool,
    "update_check_enabled": bool,
    "private_apps": str,
    "speaking_style": str,
    "spotify_client_id": str,
    "google_calendar_creds": str,
}

logger = logging.getLogger(__name__)
LIVE_GEMINI_MODELS = (
    "gemini-3.1-flash-live-preview",
    "gemini-2.5-flash-native-audio-preview-12-2025",
)


def check_google_client_file(path: str) -> None:
    """Accept only the desktop client file that Google Cloud offers for download."""
    try:
        with Path(path).open(encoding="utf-8") as stream:
            content = json.loads(stream.read(100_000))
        valid = bool(content["installed"]["client_id"])
    except (OSError, ValueError, KeyError, TypeError):
        valid = False
    if not valid:
        raise ValueError(
            text(
                "Bu dosya Google'ın masaüstü uygulaması için verdiği istemci dosyası değil.",
                "This is not the client file that Google gives for a desktop app.",
            )
        )


@dataclass
class Settings:
    # ── Provider seçimleri ─────────────────────────────────────────────────
    llm_provider: str = "gemini_flash"  # gemini_flash | ollama
    stt_provider: str = "gemini"  # gemini | vosk
    tts_provider: str = "windows"  # windows | edge_tts

    # ── API Anahtarları ────────────────────────────────────────────────────
    gemini_api_key: str = ""
    # The strongest first; the last one has by far the largest free quota.
    gemini_model: str = "gemini-helium"
    gemini_model_fallbacks: str = "gemini-4-hydrogen,gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash-lite"
    gemini_live_model: str = "gemini-3.1-flash-live-preview"
    gemini_live_model_fallbacks: str = "gemini-2.5-flash-native-audio-preview-12-2025"
    gemini_live_auto_fallback: bool = True
    spotify_client_id: str = ""
    spotify_client_secret: str = ""
    spotify_redirect_uri: str = "http://127.0.0.1:8555/spotify/callback"
    google_calendar_creds: str = ""  # credentials.json dosya yolu

    # ── Ollama ─────────────────────────────────────────────────────────────
    ollama_model: str = "llama3.2"
    ollama_base_url: str = "http://localhost:11434"

    # ── Vosk ─────────────────────────────────────────────────────────────
    vosk_model_path: str = ""  # empty: the model downloaded for the language

    # ── TTS ────────────────────────────────────────────────────────────────
    edge_tts_voice: str = "tr-TR-EmelNeural"
    windows_voice: str = ""  # empty: first voice of the language
    voice_reply_enabled: bool = True
    alarm_sound_enabled: bool = True
    alarm_snooze_minutes: int = 10

    # ── Genel ──────────────────────────────────────────────────────────────
    language: str = "tr"  # tr | en
    # Empty until the user picks a city; a guess would give the weather of the wrong place.
    default_location: str = ""
    default_country: str = ""
    default_coordinates: str = ""
    onboarding_completed: bool = False
    clipboard_history_enabled: bool = False
    screen_control_enabled: bool = False
    update_check_enabled: bool = False
    assistant_name: str = "Hoolo"
    debug_mode: bool = False
    websocket_token: str = ""
    enable_shell_tool: bool = False
    screen_capture_policy: str = "ask"  # ask | deny
    private_apps: str = "1Password, Bitwarden, KeePass, LastPass, Dashlane, Proton Pass, NordPass"
    speaking_style: str = "friendly"  # friendly | formal | playful
    codex_enabled: bool = False
    codex_allowed_roots: str = ""
    codex_model: str = "gpt-5.6-terra"
    codex_allow_api_billing: bool = False

    # ── İç kullanım (kayıt dışı) ───────────────────────────────────────────
    _db_path: str = field(default="", init=False, repr=False)

    def __post_init__(self) -> None:
        self._db_path = str(CONFIG_DIR / "hoolo.db")
        for field_name, allowed in SELECTABLE_PROVIDERS.items():
            if getattr(self, field_name) not in allowed:
                default = type(self).__dataclass_fields__[field_name].default
                setattr(self, field_name, default)
        if self.language not in LANGUAGES:
            self.language = "tr"
        if self.screen_capture_policy not in SCREEN_CAPTURE_POLICIES:
            self.screen_capture_policy = "ask"
        if self.speaking_style not in SPEAKING_STYLES:
            self.speaking_style = "friendly"
        if not isinstance(self.alarm_snooze_minutes, int) or not 1 <= self.alarm_snooze_minutes <= 120:
            self.alarm_snooze_minutes = 10
        if self.gemini_live_model not in LIVE_GEMINI_MODELS:
            self.gemini_live_model = LIVE_GEMINI_MODELS[0]
        live_fallbacks = [
            item.strip()
            for item in self.gemini_live_model_fallbacks.split(",")
            if item.strip() in LIVE_GEMINI_MODELS and item.strip() != self.gemini_live_model
        ]
        self.gemini_live_model_fallbacks = ",".join(dict.fromkeys(live_fallbacks))

    @property
    def db_path(self) -> Path:
        return Path(self._db_path)

    @property
    def resolved_vosk_model_path(self) -> Path:
        if not self.vosk_model_path:
            return CONFIG_DIR / "models" / f"vosk-{self.language}"
        path = Path(self.vosk_model_path)
        return path if path.is_absolute() else resource_root() / "backend" / path

    # ── Yükleme ────────────────────────────────────────────────────────────

    @classmethod
    def load(cls) -> Settings:
        """JSON + env var'lardan ayarları yükle."""
        data: dict = {}

        # 1. JSON dosyasından yükle
        if CONFIG_FILE.exists():
            try:
                raw = CONFIG_FILE.read_text(encoding="utf-8")
                data = json.loads(raw)
            except (OSError, ValueError) as exc:
                logger.warning("api_keys.json okunamadı: %s", exc)

        # 2. Env var'lar JSON'u override eder
        fields = cls.__dataclass_fields__
        for field_name, secret_name in SECRET_FIELD_TARGETS.items():
            if os.getenv(f"HOOLO_{field_name.upper()}") is None:
                try:
                    secret = read_secret(secret_name)
                except SecretStoreError:
                    secret = None
                if secret is not None:
                    data[field_name] = secret
        for field_name, field_def in fields.items():
            if field_name.startswith("_"):
                continue
            env_key = f"HOOLO_{field_name.upper()}"
            env_val = os.getenv(env_key)
            if env_val is not None:
                # Tip dönüşümü
                default = field_def.default if field_def.default is not field_def.default_factory else ""
                if isinstance(default, bool):
                    data[field_name] = env_val.lower() in ("true", "1", "yes")
                elif isinstance(default, int):
                    try:
                        data[field_name] = int(env_val)
                    except ValueError:
                        data[field_name] = env_val
                else:
                    data[field_name] = env_val

        # 3. Sadece bilinen alanları aktar
        known = {k: v for k, v in data.items() if k in fields and not k.startswith("_")}
        return cls(**known)._with_current_models()

    def _with_current_models(self) -> Settings:
        """Replace an order from an earlier version; models the user added by hand stay, at the end."""
        saved = self.gemini_models
        if RETIRED_GEMINI_MODELS.intersection(saved):
            self.gemini_model = type(self).gemini_model
            current = type(self).gemini_model_fallbacks.split(",")
            added = [item for item in saved if item not in RETIRED_GEMINI_MODELS and item != self.gemini_model]
            self.gemini_model_fallbacks = ",".join(dict.fromkeys([*current, *added]))
        return self

    # ── Kaydetme ───────────────────────────────────────────────────────────

    def save(self) -> None:
        """Mevcut ayarları api_keys.json'a yaz."""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        serialized = asdict(self)
        for field_name, secret_name in SECRET_FIELD_TARGETS.items():
            value = serialized.pop(field_name, "")
            if value:
                write_secret(secret_name, value)
        data = {k: v for k, v in serialized.items() if not k.startswith("_")}
        CONFIG_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    @classmethod
    def migrate_legacy_secrets(cls) -> tuple[str, ...]:
        """Move plaintext legacy values after verified Credential Manager writes."""
        store = default_secret_store()
        if store is None:
            return ()
        migrated: list[str] = []
        for path in dict.fromkeys((SOURCE_ENV_PATH, ENV_PATH)):
            migrated.extend(migrate_env_secrets(path, SECRET_ENV_TARGETS, store=store).migrated)
        migrated.extend(migrate_json_secrets(CONFIG_FILE, SECRET_FIELD_TARGETS, store=store).migrated)
        for secret_name, filename in LEGACY_TOKEN_TARGETS.items():
            legacy_path = CONFIG_DIR / filename
            existed = legacy_path.exists()
            migrate_file_secret(secret_name, legacy_path, store=store)
            if existed and not legacy_path.exists():
                migrated.append(secret_name)
        return tuple(dict.fromkeys(migrated))

    def update(self, **kwargs: Any) -> None:
        """Birden fazla ayarı güncelle ve kaydet."""
        for key, value in kwargs.items():
            if hasattr(self, key) and not key.startswith("_"):
                setattr(self, key, value)
        self.save()

    @classmethod
    def _persist(cls, values: Mapping[str, str | int | bool]) -> Settings:
        """Save non-secret fields to the settings file and return the new state."""
        update_env_file(
            ENV_PATH,
            {
                f"HOOLO_{name.upper()}": str(value).lower() if isinstance(value, bool) else str(value)
                for name, value in values.items()
            },
        )
        return cls.load()

    @classmethod
    def update_provider_preferences(cls, selections: dict[str, str]) -> Settings:
        invalid_fields = set(selections) - set(SELECTABLE_PROVIDERS)
        if invalid_fields:
            raise ValueError(f"Desteklenmeyen ayar alanı: {sorted(invalid_fields)}")
        for field_name, value in selections.items():
            if value not in SELECTABLE_PROVIDERS[field_name]:
                raise ValueError(f"Desteklenmeyen sağlayıcı: {field_name}={value}")
        return cls._persist(selections)

    @classmethod
    def update_gemini_models(cls, *, primary: str, fallbacks: list[str]) -> Settings:
        """Persist the manually ordered Gemini failover chain."""
        models = [primary.strip(), *(item.strip() for item in fallbacks)]
        if not models[0] or any(not re.fullmatch(r"[A-Za-z0-9._-]+", item) for item in models if item):
            raise ValueError(
                text(
                    "Gemini model adları yalnızca harf, sayı, nokta, alt çizgi ve tire içerebilir.",
                    "Gemini model names may only contain letters, numbers, dots, underscores and dashes.",
                )
            )
        ordered = list(dict.fromkeys(item for item in models if item))
        return cls._persist(
            {
                "gemini_model": ordered[0],
                "gemini_model_fallbacks": ",".join(ordered[1:]),
            }
        )

    @classmethod
    def update_gemini_live_preferences(
        cls,
        *,
        primary: str,
        fallbacks: list[str],
        auto_fallback: bool,
    ) -> Settings:
        """Persist the independent Gemini Live model chain."""
        ordered = list(dict.fromkeys([primary, *fallbacks]))
        if any(item not in LIVE_GEMINI_MODELS for item in ordered):
            raise ValueError(text("Desteklenmeyen Gemini Live modeli.", "This Gemini Live model is not supported."))
        return cls._persist(
            {
                "gemini_live_model": ordered[0],
                "gemini_live_model_fallbacks": ",".join(ordered[1:]),
                "gemini_live_auto_fallback": auto_fallback,
            }
        )

    @classmethod
    def update_security_preferences(cls, *, screen_capture_policy: str) -> Settings:
        if screen_capture_policy not in SCREEN_CAPTURE_POLICIES:
            raise ValueError("Ekran görüntüsü politikası ask veya deny olmalıdır.")
        return cls._persist({"screen_capture_policy": screen_capture_policy})

    @classmethod
    def update_voice_reply_preference(cls, *, enabled: bool) -> Settings:
        if not isinstance(enabled, bool):
            raise ValueError("Sesli yanıt tercihi boolean olmalıdır.")
        return cls._persist({"voice_reply_enabled": enabled})

    @classmethod
    def update_alarm_preferences(cls, *, sound_enabled: bool, snooze_minutes: int) -> Settings:
        if not isinstance(sound_enabled, bool):
            raise ValueError("Alarm sesi tercihi boolean olmalıdır.")
        if not isinstance(snooze_minutes, int) or not 1 <= snooze_minutes <= 120:
            raise ValueError(
                text(
                    "Alarm erteleme süresi 1 ile 120 dakika arasında olmalıdır.",
                    "The snooze time must be between 1 and 120 minutes.",
                )
            )
        return cls._persist(
            {
                "alarm_sound_enabled": sound_enabled,
                "alarm_snooze_minutes": snooze_minutes,
            }
        )

    @classmethod
    def update_general_preferences(cls, **values: str | bool) -> Settings:
        """Persist language, location, background mode and similar simple choices."""
        unknown = set(values) - set(GENERAL_PREFERENCES)
        if unknown or not values:
            raise ValueError(f"Desteklenmeyen ayar alanı: {sorted(unknown)}")
        cleaned: dict[str, str | int | bool] = {}
        for name, value in values.items():
            expected = GENERAL_PREFERENCES[name]
            if not isinstance(value, expected):
                raise ValueError(f"Ayar değeri geçersiz: {name}")
            cleaned[name] = value.strip() if isinstance(value, str) else value
        if cleaned.get("language", "tr") not in LANGUAGES:
            raise ValueError("Desteklenmeyen dil.")
        if cleaned.get("speaking_style", "friendly") not in SPEAKING_STYLES:
            raise ValueError("Desteklenmeyen konuşma tarzı.")
        location = cleaned.get("default_location")
        if location is not None and len(str(location)) > 80:
            raise ValueError(text("Konum en fazla 80 karakter olabilir.", "The city can have up to 80 characters."))
        if not re.fullmatch(r"([A-Z]{2})?", str(cleaned.get("default_country", ""))):
            raise ValueError(text("Ülke kodu geçersiz.", "The country code is not valid."))
        if not re.fullmatch(r"(-?\d{1,2}\.\d{1,4},-?\d{1,3}\.\d{1,4})?", str(cleaned.get("default_coordinates", ""))):
            raise ValueError(text("Şehrin konumu geçersiz.", "The position of the city is not valid."))
        client_id = cleaned.get("spotify_client_id")
        if client_id and not re.fullmatch(r"[0-9a-fA-F]{32}", str(client_id)):
            raise ValueError(
                text(
                    "Spotify Client ID 32 karakterlik bir kod olmalıdır.",
                    "The Spotify Client ID is a code of 32 characters.",
                )
            )
        google_file = cleaned.get("google_calendar_creds")
        if google_file:
            check_google_client_file(str(google_file))
        ollama_url = cleaned.get("ollama_base_url")
        if ollama_url is not None and not re.fullmatch(
            r"http://(localhost|127\.0\.0\.1)(:\d{1,5})?/?", str(ollama_url)
        ):
            raise ValueError(
                text(
                    "Ollama adresi bu bilgisayarda olmalıdır (http://localhost:11434 gibi).",
                    "The Ollama address must be on this computer (such as http://localhost:11434).",
                )
            )
        ollama_model = cleaned.get("ollama_model")
        if ollama_model is not None and not re.fullmatch(r"[A-Za-z0-9._:/-]{1,100}", str(ollama_model)):
            raise ValueError(text("Ollama model adı geçersiz.", "The Ollama model name is not valid."))
        return cls._persist(cleaned)

    @classmethod
    def update_secret(cls, field_name: str, value: str) -> Settings:
        """Store a credential in the Windows vault; an empty value removes it."""
        secret_name = SECRET_FIELD_TARGETS.get(field_name)
        if secret_name is None:
            raise ValueError(f"Desteklenmeyen gizli alan: {field_name}")
        cleaned = value.strip()
        if any(character.isspace() for character in cleaned):
            raise ValueError(text("Anahtar boşluk içeremez.", "The key must not contain spaces."))
        if cleaned:
            write_secret(secret_name, cleaned)
        else:
            delete_secret(secret_name)
        # A value left in the process environment would hide the vault entry.
        os.environ.pop(f"HOOLO_{field_name.upper()}", None)
        return cls.load()

    @classmethod
    def update_codex_preferences(cls, *, enabled: bool, allowed_roots: list[str]) -> Settings:
        """Persist the bounded Codex worker policy without enabling API billing."""
        if not isinstance(enabled, bool):
            raise ValueError("Codex etkinlik tercihi boolean olmalıdır.")
        normalized: list[str] = []
        for value in allowed_roots:
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Codex proje kökleri boş olmayan metinler olmalıdır.")
            try:
                root = Path(value).expanduser().resolve(strict=True)
            except (OSError, RuntimeError) as exc:
                raise ValueError("Codex proje kökü mevcut olmalıdır.") from exc
            if not root.is_dir():
                raise ValueError("Codex proje kökü bir klasör olmalıdır.")
            if str(root) not in normalized:
                normalized.append(str(root))
        if enabled and not normalized:
            raise ValueError("Codex etkinleştirilirken en az bir proje kökü gereklidir.")
        return cls._persist(
            {
                "codex_enabled": enabled,
                "codex_allowed_roots": os.pathsep.join(normalized),
                "codex_allow_api_billing": False,
            }
        )

    # ── Yardımcılar ────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        """Tool registry'nin config kontrolü için."""
        return {k: v for k, v in asdict(self).items() if not k.startswith("_")}

    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key.strip())

    @property
    def gemini_models(self) -> list[str]:
        """Primary Gemini model followed by a de-duplicated fallback order."""
        models = [self.gemini_model.strip()]
        models.extend(item.strip() for item in self.gemini_model_fallbacks.split(","))
        return list(dict.fromkeys(item for item in models if item))

    @property
    def gemini_live_models(self) -> list[str]:
        """Primary Gemini Live model followed by its validated fallback chain."""
        models = [self.gemini_live_model]
        models.extend(item.strip() for item in self.gemini_live_model_fallbacks.split(","))
        return list(dict.fromkeys(item for item in models if item in LIVE_GEMINI_MODELS))

    def has_spotify(self) -> bool:
        return bool(self.spotify_client_id.strip() and self.spotify_client_secret.strip())

    def has_google_calendar(self) -> bool:
        return bool(self.google_calendar_creds.strip())

    def __repr__(self) -> str:
        # API key'leri gizle
        safe = self.to_dict()
        for key in (
            "gemini_api_key",
            "spotify_client_id",
            "spotify_client_secret",
            "websocket_token",
        ):
            if safe.get(key):
                safe[key] = "***"
        return f"Settings({safe})"
