import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from config.settings import Settings
from core import spotify_auth


class SpotifyAuthTests(unittest.TestCase):
    def tearDown(self) -> None:
        spotify_auth.reset_pending_spotify_states()

    def test_snapshot_never_exposes_credentials_and_reports_cached_connection(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            token_path = Path(temp_dir) / "spotify_token.json"
            token_path.write_text(
                json.dumps({"access_token": "access-secret", "refresh_token": "refresh-secret"}), encoding="utf-8"
            )
            settings = Settings(spotify_client_id="client-secret-id", spotify_client_secret="client-secret-value")
            with (
                patch("core.spotify_auth.SPOTIFY_TOKEN_PATH", token_path),
                patch("core.spotify_auth.SPOTIPY_AVAILABLE", True),
                patch("core.spotify_auth.json_secret_available", return_value=True),
            ):
                snapshot = spotify_auth.spotify_connection_snapshot(settings)

        self.assertTrue(snapshot["connected"])
        self.assertNotIn("access-secret", repr(snapshot))
        self.assertNotIn("client-secret-value", repr(snapshot))

    def test_authorization_uses_short_lived_single_use_state(self) -> None:
        oauth = Mock()
        oauth.get_authorize_url.side_effect = lambda state: f"https://accounts.spotify.com/authorize?state={state}"
        settings = Settings(spotify_client_id="client", spotify_client_secret="secret")
        with patch("core.spotify_auth._oauth", return_value=oauth):
            url = spotify_auth.begin_spotify_authorization(settings)
            state = url.rsplit("=", 1)[1]
            oauth.get_access_token.return_value = {"access_token": "token"}
            spotify_auth.complete_spotify_authorization(settings, code="code", state=state)
            with self.assertRaises(ValueError):
                spotify_auth.complete_spotify_authorization(settings, code="code", state=state)

        oauth.get_access_token.assert_called_once_with("code", as_dict=True, check_cache=False)

    def test_expired_or_unknown_state_is_rejected(self) -> None:
        spotify_auth._pending_states["expired"] = time.monotonic() - 1
        with self.assertRaises(ValueError):
            spotify_auth.complete_spotify_authorization(
                Settings(spotify_client_id="client", spotify_client_secret="secret"),
                code="code",
                state="expired",
            )

    def test_rejects_non_spotify_authorization_host(self) -> None:
        oauth = Mock()
        oauth.get_authorize_url.return_value = "https://example.com/authorize"
        settings = Settings(spotify_client_id="client", spotify_client_secret="secret")
        with patch("core.spotify_auth._oauth", return_value=oauth):
            with self.assertRaisesRegex(RuntimeError, "güvenli yetkilendirme"):
                spotify_auth.begin_spotify_authorization(settings)


if __name__ == "__main__":
    unittest.main()
