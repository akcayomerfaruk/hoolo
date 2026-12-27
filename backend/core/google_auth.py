"""One OAuth flow for every Google feature, with a separate token per permission."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from config.settings import CONFIG_DIR
from core.messages import text
from core.secret_store import SecretStoreError, read_json_secret, write_json_secret

logger = logging.getLogger(__name__)

CONSENT_TIMEOUT_SECONDS = 180


class GoogleUnavailable(RuntimeError):
    """A Google failure whose text can be told to the user."""


@dataclass(frozen=True)
class GoogleAccess:
    api: str
    version: str
    scopes: tuple[str, ...]
    secret_name: str
    legacy_file: str


def _ask_for_consent(flow: Any) -> Any:
    """Wait for the browser, but not forever when the page was simply closed."""
    try:
        return flow.run_local_server(port=0, timeout_seconds=CONSENT_TIMEOUT_SECONDS)
    except AttributeError as exc:  # The library fails this way when nobody answered in time.
        raise GoogleUnavailable(
            text("Google izni zamanında verilmedi.", "The permission was not given in time.")
        ) from exc


def build_service(access: GoogleAccess, credentials_path: str) -> Any:
    """Return an API client, asking for consent in the browser when needed."""
    try:
        from google.auth.exceptions import RefreshError
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise GoogleUnavailable(
            text("Google bağlantısı bu sürümde kurulu değil.", "The Google connection is not part of this version.")
        ) from exc

    scopes = list(access.scopes)
    credentials: Any = None
    try:
        saved = read_json_secret(access.secret_name, CONFIG_DIR / access.legacy_file)
        if saved:
            credentials = Credentials.from_authorized_user_info(saved, scopes)
    except (SecretStoreError, OSError, ValueError) as exc:
        logger.warning("Kayıtlı Google izni okunamadı, yeniden istenecek: %s", exc)

    if credentials is None or not credentials.valid:
        refreshed = False
        if credentials is not None and credentials.expired and credentials.refresh_token:
            try:
                credentials.refresh(Request())
                refreshed = True
            except RefreshError:
                logger.info("Google izninin süresi dolmuş, yeniden istenecek.")
        if not refreshed:
            path = Path(credentials_path)
            if not path.is_file():
                raise GoogleUnavailable(
                    text(
                        "Google OAuth istemci dosyası bulunamadı. Ayarlardaki yolu kontrol et.",
                        "The Google client file was not found. Choose it again in the settings.",
                    )
                )
            credentials = _ask_for_consent(InstalledAppFlow.from_client_secrets_file(str(path), scopes))
        write_json_secret(access.secret_name, json.loads(credentials.to_json()))
    return build(access.api, access.version, credentials=credentials, cache_discovery=False)
