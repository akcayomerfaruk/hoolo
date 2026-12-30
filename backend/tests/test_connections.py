from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from api.handlers import settings as handlers
from api.protocol import RequestError
from config.settings import Settings
from core.google_auth import GoogleUnavailable, _ask_for_consent


def test_google_errors_reach_the_user() -> None:
    context: Any = AsyncMock()
    with (
        patch.object(handlers, "build_service", side_effect=GoogleUnavailable("dosya yok")),
        pytest.raises(RequestError, match="dosya yok"),
    ):
        asyncio.run(handlers.start_google(context, handlers.GoogleService(request_id="r", service="calendar")))


def test_removing_a_connection_deletes_the_token(tmp_path: Path) -> None:
    (tmp_path / "gmail_token.json").touch()
    context: Any = AsyncMock()
    with (
        patch.object(handlers, "delete_secret") as delete,
        patch.object(handlers, "CONFIG_DIR", tmp_path),
        patch.object(handlers, "provider_snapshot", AsyncMock(return_value={})),
    ):
        asyncio.run(handlers.remove_connection(context, handlers.ConnectionTarget(request_id="r", service="gmail")))
    delete.assert_called_once_with("gmail-oauth-token")
    assert not (tmp_path / "gmail_token.json").exists()


def test_closed_consent_page_is_not_a_crash() -> None:
    class Flow:
        def run_local_server(self, **_options: Any) -> None:
            raise AttributeError("'NoneType' object has no attribute 'replace'")

    with pytest.raises(GoogleUnavailable):
        _ask_for_consent(Flow())


def test_only_a_desktop_client_file_is_accepted(tmp_path: Path) -> None:
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    good.write_text(json.dumps({"installed": {"client_id": "x"}}), encoding="utf-8")
    bad.write_text(json.dumps({"web": {}}), encoding="utf-8")
    with patch.object(Settings, "_persist", side_effect=lambda values: values):
        assert Settings.update_general_preferences(google_calendar_creds=str(good))
        for values in ({"google_calendar_creds": str(bad)}, {"spotify_client_id": "short"}):
            with pytest.raises(ValueError):
                Settings.update_general_preferences(**values)
