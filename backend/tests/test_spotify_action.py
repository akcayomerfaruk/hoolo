import unittest
from unittest.mock import Mock, patch

from actions.spotify import _control
from config.settings import Settings


class SpotifyActionTests(unittest.TestCase):
    def test_status_reads_playback_without_exposing_device_name(self) -> None:
        client = Mock()
        client.current_playback.return_value = {
            "is_playing": True,
            "item": {"name": "Şarkı", "artists": [{"name": "Sanatçı"}]},
            "device": {"name": "Ömer'in özel cihazı", "type": "Computer", "volume_percent": 72},
        }
        with patch("actions.spotify.create_spotify_client", return_value=client):
            result = _control("", "status", Settings())

        self.assertIn("Spotify bağlantısı doğrulandı", result)
        self.assertIn("Sanatçı - Şarkı", result)
        self.assertNotIn("Ömer", result)

    def test_status_handles_no_active_playback(self) -> None:
        client = Mock()
        client.current_playback.return_value = None
        with patch("actions.spotify.create_spotify_client", return_value=client):
            result = _control("", "status", Settings())
        self.assertIn("aktif oynatma yok", result)

    def test_searches_and_starts_the_selected_track(self) -> None:
        client = Mock()
        client.search.return_value = {
            "tracks": {
                "items": [
                    {
                        "uri": "spotify:track:123",
                        "name": "Türk Marşı",
                        "artists": [{"name": "Sanatçı"}],
                    }
                ]
            },
        }
        with patch("actions.spotify.create_spotify_client", return_value=client):
            result = _control("Türk Marşı", "play", Settings())

        client.search.assert_called_once_with(q="Türk Marşı", limit=1, type="track")
        client.start_playback.assert_called_once_with(uris=["spotify:track:123"])
        self.assertEqual(result, "Çalınıyor: Sanatçı - Türk Marşı")

    def test_premium_error_does_not_open_another_service(self) -> None:
        client = Mock()
        client.search.return_value = {
            "tracks": {"items": [{"uri": "spotify:track:123", "name": "Şarkı", "artists": [{"name": "Sanatçı"}]}]},
        }
        client.start_playback.side_effect = type("SpotifyFailure", (Exception,), {"http_status": 403})()
        with (
            patch("actions.spotify.create_spotify_client", return_value=client),
            patch("actions.spotify.os.startfile", create=True) as startfile,
        ):
            result = _control("Şarkı", "play", Settings())

        self.assertIn("Premium", result)
        startfile.assert_not_called()


if __name__ == "__main__":
    unittest.main()
