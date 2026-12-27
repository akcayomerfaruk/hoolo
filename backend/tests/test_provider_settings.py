import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

from config.provider_status import Readiness, build_provider_settings_snapshot, look_for_ollama
from config.settings import Settings
from providers import list_providers


class ProviderPreferencePersistenceTests(unittest.TestCase):
    def test_credential_manager_value_is_used_when_env_is_absent(self) -> None:
        with (
            patch("config.settings.CONFIG_FILE", Path("missing-config.json")),
            patch(
                "config.settings.read_secret",
                side_effect=lambda name: "vault-secret" if name == "gemini-api-key" else None,
            ),
            patch.dict(os.environ, {}, clear=True),
        ):
            settings = Settings.load()
        self.assertEqual(settings.gemini_api_key, "vault-secret")

    def test_voice_reply_preference_persists_without_touching_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            env_path = Path(temp_dir) / ".env"
            env_path.write_text("HOOLO_GEMINI_API_KEY=keep-secret\n", encoding="utf-8")
            with (
                patch("config.settings.ENV_PATH", env_path),
                patch.dict(os.environ, {}, clear=True),
            ):
                disabled = Settings.update_voice_reply_preference(enabled=False)
                enabled = Settings.update_voice_reply_preference(enabled=True)

            saved = env_path.read_text(encoding="utf-8")
            self.assertIn("HOOLO_GEMINI_API_KEY=keep-secret", saved)
            self.assertEqual(saved.count("HOOLO_VOICE_REPLY_ENABLED="), 1)
            self.assertIn("HOOLO_VOICE_REPLY_ENABLED=true", saved)
            self.assertFalse(disabled.voice_reply_enabled)
            self.assertTrue(enabled.voice_reply_enabled)

        with self.assertRaises(ValueError):
            Settings.update_voice_reply_preference(enabled="false")  # type: ignore[arg-type]

    def test_alarm_preferences_persist_without_touching_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            env_path = Path(temp_dir) / ".env"
            env_path.write_text("HOOLO_GEMINI_API_KEY=keep-secret\n", encoding="utf-8")
            with (
                patch("config.settings.ENV_PATH", env_path),
                patch.dict(os.environ, {}, clear=True),
            ):
                updated = Settings.update_alarm_preferences(sound_enabled=False, snooze_minutes=15)

            saved = env_path.read_text(encoding="utf-8")
            self.assertIn("HOOLO_GEMINI_API_KEY=keep-secret", saved)
            self.assertIn("HOOLO_ALARM_SOUND_ENABLED=false", saved)
            self.assertIn("HOOLO_ALARM_SNOOZE_MINUTES=15", saved)
            self.assertFalse(updated.alarm_sound_enabled)
            self.assertEqual(updated.alarm_snooze_minutes, 15)

        with self.assertRaises(ValueError):
            Settings.update_alarm_preferences(sound_enabled=True, snooze_minutes=0)

    def test_codex_preferences_persist_allowlist_and_force_paid_fallback_off(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            env_path = Path(temp_dir) / ".env"
            project_root = Path(temp_dir) / "project"
            project_root.mkdir()
            env_path.write_text(
                "HOOLO_GEMINI_API_KEY=keep-secret\nHOOLO_CODEX_ALLOW_API_BILLING=true\n",
                encoding="utf-8",
            )
            with (
                patch("config.settings.ENV_PATH", env_path),
                patch.dict(os.environ, {}, clear=True),
            ):
                updated = Settings.update_codex_preferences(
                    enabled=True,
                    allowed_roots=[str(project_root), str(project_root)],
                )

            saved = env_path.read_text(encoding="utf-8")
            self.assertIn("HOOLO_GEMINI_API_KEY=keep-secret", saved)
            self.assertEqual(saved.count("HOOLO_CODEX_ALLOWED_ROOTS="), 1)
            self.assertIn(f"HOOLO_CODEX_ALLOWED_ROOTS={project_root.resolve()}", saved)
            self.assertIn("HOOLO_CODEX_ALLOW_API_BILLING=false", saved)
            self.assertTrue(updated.codex_enabled)
            self.assertFalse(updated.codex_allow_api_billing)

        with self.assertRaises(ValueError):
            Settings.update_codex_preferences(enabled=True, allowed_roots=[])

    def test_live_model_preferences_are_independent_and_preserve_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            env_path = Path(temp_dir) / ".env"
            env_path.write_text("HOOLO_GEMINI_API_KEY=keep-live-secret\n", encoding="utf-8")
            with (
                patch("config.settings.ENV_PATH", env_path),
                patch.dict(os.environ, {}, clear=False),
            ):
                updated = Settings.update_gemini_live_preferences(
                    primary="gemini-2.5-flash-native-audio-preview-12-2025",
                    fallbacks=["gemini-3.1-flash-live-preview"],
                    auto_fallback=False,
                )

            saved = env_path.read_text(encoding="utf-8")
            self.assertIn("HOOLO_GEMINI_API_KEY=keep-live-secret", saved)
            self.assertIn("HOOLO_GEMINI_LIVE_MODEL=gemini-2.5-flash-native-audio-preview-12-2025", saved)
            self.assertEqual(updated.gemini_live_models[0], "gemini-2.5-flash-native-audio-preview-12-2025")
            self.assertFalse(updated.gemini_live_auto_fallback)

        with self.assertRaises(ValueError):
            Settings.update_gemini_live_preferences(
                primary="unknown-live-model",
                fallbacks=[],
                auto_fallback=True,
            )

    def test_update_changes_only_provider_lines_and_preserves_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            env_path = Path(temp_dir) / ".env"
            env_path.write_text(
                "HOOLO_GEMINI_API_KEY=keep-this-secret\n"
                "HOOLO_LLM_PROVIDER=gemini_flash\n"
                "HOOLO_STT_PROVIDER=gemini\n"
                "HOOLO_TTS_PROVIDER=edge_tts\n",
                encoding="utf-8",
            )
            with (
                patch("config.settings.ENV_PATH", env_path),
                patch.dict(
                    os.environ,
                    {
                        "HOOLO_LLM_PROVIDER": "gemini_flash",
                        "HOOLO_STT_PROVIDER": "gemini",
                        "HOOLO_TTS_PROVIDER": "edge_tts",
                    },
                ),
            ):
                updated = Settings.update_provider_preferences(
                    {
                        "llm_provider": "ollama",
                        "stt_provider": "vosk",
                        "tts_provider": "windows",
                    }
                )

            saved = env_path.read_text(encoding="utf-8")
            self.assertIn("HOOLO_GEMINI_API_KEY=keep-this-secret", saved)
            self.assertIn("HOOLO_LLM_PROVIDER=ollama", saved)
            self.assertEqual(updated.llm_provider, "ollama")
            self.assertEqual(updated.stt_provider, "vosk")
            self.assertEqual(updated.tts_provider, "windows")

    def test_invalid_legacy_provider_falls_back_to_supported_default(self) -> None:
        settings = Settings(llm_provider="gemini_live", stt_provider="whisper")
        self.assertEqual(settings.llm_provider, "gemini_flash")
        self.assertEqual(settings.stt_provider, "gemini")

    def test_security_preference_updates_only_screen_policy(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            env_path = Path(temp_dir) / ".env"
            env_path.write_text("HOOLO_GEMINI_API_KEY=keep-secret\n", encoding="utf-8")
            with (
                patch("config.settings.ENV_PATH", env_path),
                patch.dict(os.environ, {}, clear=False),
            ):
                updated = Settings.update_security_preferences(screen_capture_policy="deny")
            saved = env_path.read_text(encoding="utf-8")
            self.assertIn("HOOLO_GEMINI_API_KEY=keep-secret", saved)
            self.assertIn("HOOLO_SCREEN_CAPTURE_POLICY=deny", saved)
            self.assertEqual(updated.screen_capture_policy, "deny")

        with self.assertRaises(ValueError):
            Settings.update_security_preferences(screen_capture_policy="always")


class ProviderReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def test_unimplemented_providers_are_not_registered(self) -> None:
        self.assertNotIn("gemini_live", list_providers("llm"))
        self.assertNotIn("openai", list_providers("llm"))
        self.assertNotIn("whisper", list_providers("stt"))

    async def test_snapshot_exposes_only_supported_choices_and_no_secret_value(self) -> None:
        settings = Settings(gemini_api_key="super-secret-value")

        with (
            patch(
                "config.provider_status._ollama_readiness",
                new=AsyncMock(return_value=Readiness("service_unavailable", "kapalı", True)),
            ),
            patch(
                "config.provider_status._module_available",
                side_effect=lambda name: name not in {"vosk", "edge_tts"},
            ),
        ):
            snapshot = await build_provider_settings_snapshot(settings)

        self.assertEqual(
            [provider["id"] for provider in snapshot["groups"]["llm"]],
            ["gemini_flash", "ollama"],
        )
        self.assertEqual(
            [provider["id"] for provider in snapshot["groups"]["stt"]],
            ["gemini", "vosk"],
        )
        self.assertNotIn("super-secret-value", repr(snapshot))
        self.assertTrue(snapshot["credentials"]["gemini_api_key"]["configured"])
        self.assertEqual(snapshot["alarm"], {"sound_enabled": True, "snooze_minutes": 10})
        self.assertEqual(snapshot["groups"]["stt"][1]["status"], "missing_dependency")
        self.assertEqual([provider["id"] for provider in snapshot["groups"]["tts"]], ["windows"])

    async def test_vosk_package_and_model_readiness_are_separate(self) -> None:
        settings = Settings(vosk_model_path="missing-vosk-model")
        with (
            patch(
                "config.provider_status._ollama_readiness",
                new=AsyncMock(return_value=Readiness("service_unavailable", "kapalı", True)),
            ),
            patch("config.provider_status._module_available", return_value=True),
        ):
            snapshot = await build_provider_settings_snapshot(settings)

        vosk = snapshot["groups"]["stt"][1]
        self.assertEqual(vosk["status"], "model_missing")
        self.assertFalse(vosk["can_select"])

    async def test_snapshot_keeps_saved_primary_separate_from_session_model(self) -> None:
        settings = Settings(
            gemini_model="gemini-3.6-flash",
            gemini_model_fallbacks="gemini-3.5-flash,gemini-3.5-flash-lite",
        )
        with (
            patch(
                "config.provider_status._ollama_readiness",
                new=AsyncMock(return_value=Readiness("service_unavailable", "kapalı", True)),
            ),
            patch("config.provider_status._module_available", return_value=True),
        ):
            snapshot = await build_provider_settings_snapshot(
                settings,
                active_gemini_model="gemini-3.5-flash-lite",
            )

        self.assertEqual(snapshot["gemini_models"]["primary"], "gemini-3.6-flash")
        self.assertEqual(
            snapshot["gemini_models"]["fallbacks"],
            ["gemini-3.5-flash", "gemini-3.5-flash-lite"],
        )
        self.assertEqual(snapshot["gemini_models"]["active"], "gemini-3.5-flash-lite")

    async def test_ollama_is_only_searched_when_someone_looks(self) -> None:
        searches: list[str] = []

        def offline(request: httpx.Request) -> httpx.Response:
            searches.append(str(request.url))
            raise httpx.ConnectError("closed")

        real_client = httpx.AsyncClient
        turkish = Settings(language="tr")
        with (
            patch.dict("config.provider_status._ollama_models", clear=True),
            patch(
                "config.provider_status.httpx.AsyncClient",
                side_effect=lambda **_: real_client(transport=httpx.MockTransport(offline)),
            ),
        ):
            for settings in (turkish, Settings(language="en"), turkish):
                snapshot = await build_provider_settings_snapshot(settings)
                self.assertFalse(snapshot["groups"]["llm"][1]["can_select"])
            self.assertEqual(len(searches), 1)

            await look_for_ollama(turkish)
            self.assertEqual(len(searches), 2)

            await build_provider_settings_snapshot(Settings(ollama_base_url="http://localhost:11999"))
            self.assertEqual(len(searches), 3)


if __name__ == "__main__":
    unittest.main()
