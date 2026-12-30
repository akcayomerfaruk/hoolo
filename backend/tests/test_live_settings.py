from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from dotenv import dotenv_values

from config.env_file import update_env_file
from config.settings import Settings
from core.agent import HooloAgent
from core.context_builder import ContextBuilder
from core.session import Session
from core.voice import VoiceController
from providers.base import LLMResponse, ProviderError
from providers.factory import create_llm
from tests.support.providers import QueueSTT, RecordingTTS, ScriptedLLM


@pytest.mark.parametrize("value", [r"C:\Yeni Klasör\it's #1", 'say "hi"', "düz", r"C:\new\table", ""])
def test_settings_file_round_trips_awkward_values(tmp_path: Path, value: str) -> None:
    path = tmp_path / ".env"
    path.write_text("# keep me\nHOOLO_OTHER=1\nHOOLO_SAMPLE=old", encoding="utf-8")
    with patch.dict("os.environ"):
        update_env_file(path, {"HOOLO_SAMPLE": value})
    assert dotenv_values(path)["HOOLO_SAMPLE"] == value
    assert path.read_text(encoding="utf-8").startswith("# keep me\nHOOLO_OTHER=1\n")


@pytest.mark.parametrize("values", [{"HOOLO_A": "x\nHOOLO_ENABLE_SHELL_TOOL=true"}, {"PATH": "x"}])
def test_settings_file_rejects_injected_lines_and_foreign_keys(tmp_path: Path, values: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        update_env_file(tmp_path / ".env", values)
    assert not (tmp_path / ".env").exists()


def test_general_preferences_are_validated(tmp_path: Path) -> None:
    with patch("config.settings.ENV_PATH", tmp_path / ".env"), patch.dict("os.environ"):
        saved = Settings.update_general_preferences(
            language="en", default_location="  İzmir ", onboarding_completed=True
        )
        assert (saved.language, saved.default_location, saved.onboarding_completed) == ("en", "İzmir", True)
        place = {"default_country": "AR", "default_location": "Ushuaia", "default_coordinates": "-54.81,-68.31"}
        assert Settings.update_general_preferences(**place).default_coordinates == "-54.81,-68.31"
        # Another country: the old city does not belong to it.
        gone = {"default_country": "TR", "default_location": "", "default_coordinates": ""}
        assert Settings.update_general_preferences(**gone).default_location == ""
        for bad in (
            {"language": "de"},
            {"ollama_context": 4096},
            {"default_location": "x" * 81},
            {"default_country": "Türkiye"},
            {"default_coordinates": "41.01,28.95/../x"},
            {"ollama_base_url": "http://example.com:11434"},
            {"ollama_base_url": "http://localhost:11434@evil.test"},
            {"enable_shell_tool": True},
            {"onboarding_completed": "yes"},
        ):
            with pytest.raises(ValueError):
                Settings.update_general_preferences(**bad)  # type: ignore[arg-type]


def test_hoolo_starts_without_a_key_and_explains_what_is_missing() -> None:
    llm = create_llm(Settings())
    with pytest.raises(ProviderError) as caught:
        asyncio.run(llm.chat("", [], []))
    assert caught.value.code == "not_configured"


def test_new_settings_replace_providers_without_losing_the_conversation(isolated_db: Path) -> None:
    async def scenario() -> None:
        agent = HooloAgent(Settings())
        old_llm, new_llm = ScriptedLLM([LLMResponse(text="bir")]), ScriptedLLM([LLMResponse(text="iki")])
        old_llm.close = AsyncMock()  # type: ignore[attr-defined]
        tts, stt = RecordingTTS(), QueueSTT()
        agent._llm, agent._stt, agent._tts = old_llm, stt, tts
        agent._voice = VoiceController(tts)
        agent._session = Session(old_llm, ContextBuilder(4096), None, agent._voice)
        await agent.send_text("birinci")

        new_tts, new_stt = RecordingTTS(), QueueSTT()
        with (
            patch("core.agent.create_llm", return_value=new_llm),
            patch("core.agent.create_stt", return_value=new_stt),
            patch("core.agent.create_tts", return_value=new_tts),
            patch("core.agent.tool_registry.initialize_tools"),
        ):
            await agent.apply_settings(Settings(llm_provider="ollama"))
        await agent.send_text("ikinci")

        assert [item["content"] for item in new_llm.requests[0]["messages"]] == ["birinci", "bir", "ikinci"]
        assert (tts.spoken, new_tts.spoken) == (["bir"], ["iki"])
        assert agent._stt is new_stt
        old_llm.close.assert_awaited_once()  # type: ignore[attr-defined]

    asyncio.run(scenario())
