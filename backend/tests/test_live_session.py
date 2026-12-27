import unittest
from types import SimpleNamespace
from unittest.mock import patch

from config.settings import Settings
from core.live_session import create_ephemeral_live_session


class LiveSessionProvisionTests(unittest.TestCase):
    def test_ephemeral_token_is_constrained_and_permanent_key_is_not_returned(self) -> None:
        create = unittest.mock.Mock(return_value=SimpleNamespace(name="auth-token-123"))
        client = SimpleNamespace(auth_tokens=SimpleNamespace(create=create))
        settings = Settings(gemini_api_key="permanent-secret")

        with (
            patch("core.live_session.genai.Client", return_value=client) as client_factory,
            patch("core.live_session.live_function_declarations", return_value=[]),
            patch("core.live_session._system_instruction", return_value="Hoolo live instruction"),
        ):
            result = create_ephemeral_live_session(settings, "gemini-3.1-flash-live-preview")

        self.assertEqual(result["token"], "auth-token-123")
        self.assertEqual(result["model"], "gemini-3.1-flash-live-preview")
        self.assertNotIn("permanent-secret", repr(result))
        self.assertNotIn("tools", result["config"])
        client_factory.assert_called_once()
        token_config = create.call_args.kwargs["config"]
        self.assertEqual(token_config.uses, 1)
        self.assertEqual(token_config.live_connect_constraints.model, "gemini-3.1-flash-live-preview")

    def test_unsupported_model_is_rejected_before_network_use(self) -> None:
        with self.assertRaises(ValueError):
            create_ephemeral_live_session(Settings(gemini_api_key="configured"), "unknown")


if __name__ == "__main__":
    unittest.main()
