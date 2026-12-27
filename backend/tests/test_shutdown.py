import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from api.server import configure_shutdown, shutdown_backend


class ShutdownEndpointTests(unittest.IsolatedAsyncioTestCase):
    def tearDown(self) -> None:
        configure_shutdown(None)

    async def test_accepts_authenticated_shutdown_request(self) -> None:
        calls: list[str] = []
        configure_shutdown(lambda: calls.append("shutdown"))

        with patch(
            "api.server.Settings.load",
            return_value=SimpleNamespace(websocket_token="secret"),
        ):
            response = await shutdown_backend("Bearer secret")

        self.assertEqual(response, {"status": "shutting_down"})
        self.assertEqual(calls, ["shutdown"])

    async def test_rejects_wrong_shutdown_token(self) -> None:
        configure_shutdown(lambda: self.fail("unauthorized callback çalıştı"))

        with patch(
            "api.server.Settings.load",
            return_value=SimpleNamespace(websocket_token="secret"),
        ):
            with self.assertRaises(HTTPException) as caught:
                await shutdown_backend("Bearer wrong")

        self.assertEqual(caught.exception.status_code, 403)

    async def test_requires_configured_shutdown_handler(self) -> None:
        configure_shutdown(None)

        with patch(
            "api.server.Settings.load",
            return_value=SimpleNamespace(websocket_token="secret"),
        ):
            with self.assertRaises(HTTPException) as caught:
                await shutdown_backend("Bearer secret")

        self.assertEqual(caught.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
