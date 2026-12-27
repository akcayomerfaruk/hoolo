import os
import unittest
from unittest.mock import patch

from config.settings import Settings
from providers.base import ProviderError
from providers.gemini_errors import classify_gemini_error


class FakeApiError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class GeminiProviderErrorTests(unittest.TestCase):
    def test_quota_error_is_user_safe_and_not_retryable(self) -> None:
        error = classify_gemini_error(FakeApiError(429, "RESOURCE_EXHAUSTED quota exceeded"))
        self.assertIsInstance(error, ProviderError)
        self.assertEqual(error.code, "quota_exceeded")
        self.assertFalse(error.retryable)
        self.assertNotIn("Traceback", str(error))

    def test_gemini_model_is_configurable(self) -> None:
        with patch.dict(os.environ, {"HOOLO_GEMINI_MODEL": "test-flash"}):
            self.assertEqual(Settings.load().gemini_model, "test-flash")

    def test_default_model_order_matches_the_configured_failover_chain(self) -> None:
        settings = Settings()

        self.assertEqual(
            settings.gemini_models,
            [
                "gemini-3.6-flash",
                "gemini-3.5-flash",
                "gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite",
                "gemini-3-flash",
                "gemini-2.5-flash",
                "gemini-2.5-flash-lite",
                "gemini-2-flash",
                "gemini-2-flash-lite",
            ],
        )


if __name__ == "__main__":
    unittest.main()
