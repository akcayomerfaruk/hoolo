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

    def test_an_order_from_an_earlier_version_becomes_the_current_one(self) -> None:
        saved = {
            "HOOLO_GEMINI_MODEL": "gemini-3.5-flash",
            "HOOLO_GEMINI_MODEL_FALLBACKS": "gemini-3.6-flash,my-model,gemini-2-flash-lite",
        }
        with patch.dict(os.environ, saved):
            self.assertEqual(Settings.load().gemini_models, [*Settings().gemini_models, "my-model"])

    def test_an_order_of_current_models_is_kept(self) -> None:
        saved = {
            "HOOLO_GEMINI_MODEL": "gemini-3.5-flash-lite",
            "HOOLO_GEMINI_MODEL_FALLBACKS": "gemini-helium",
        }
        with patch.dict(os.environ, saved):
            self.assertEqual(Settings.load().gemini_models, ["gemini-3.5-flash-lite", "gemini-helium"])

    def test_default_model_order_matches_the_configured_failover_chain(self) -> None:
        settings = Settings()

        self.assertEqual(
            settings.gemini_models,
            [
                "gemini-helium",
                "gemini-4-hydrogen",
                "gemini-3.8-flash",
                "gemini-3.6-flash",
                "gemini-3.5-flash-lite",
            ],
        )


if __name__ == "__main__":
    unittest.main()
