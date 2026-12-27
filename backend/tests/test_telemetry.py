import unittest

from core.telemetry import RuntimeTelemetry


class RuntimeTelemetryTests(unittest.TestCase):
    def test_tracks_usage_and_provider_metadata(self) -> None:
        telemetry = RuntimeTelemetry()
        telemetry.configure(
            provider="gemini_flash",
            model="gemini-test",
            stt_provider="gemini",
            tts_provider="edge_tts",
        )
        telemetry.record_success(
            input_tokens=120,
            output_tokens=30,
            total_tokens=150,
            latency_ms=420,
        )

        snapshot = telemetry.snapshot()
        self.assertEqual(snapshot["status"], "available")
        self.assertEqual(snapshot["request_count"], 1)
        self.assertEqual(snapshot["total_tokens"], 150)
        self.assertEqual(snapshot["last_latency_ms"], 420)

    def test_exposes_quota_state_without_raw_traceback(self) -> None:
        telemetry = RuntimeTelemetry()
        telemetry.record_error(
            code="quota_exceeded",
            message="Kota doldu",
            latency_ms=75,
        )
        snapshot = telemetry.snapshot()
        self.assertEqual(snapshot["status"], "quota_exceeded")
        self.assertEqual(snapshot["last_error_code"], "quota_exceeded")
        self.assertNotIn("Traceback", snapshot["last_error_message"])


if __name__ == "__main__":
    unittest.main()
