import asyncio
import subprocess
from unittest.mock import AsyncMock, patch

from actions.browser_tabs import browser_tab_control
from actions.clock import windows_clock_alarm
from core.desktop_capabilities import WindowsDesktopCapability, resolve_browser
from core.security import human_verification_denial


def test_powershell_failure_is_sanitized() -> None:
    capability = WindowsDesktopCapability()
    failed = subprocess.CompletedProcess([], 1, "", "private path and details")
    with patch("core.desktop_capabilities.run_hidden", return_value=failed):
        result = capability._run("-Action", "clock_list")
    assert result == {
        "ok": False,
        "code": "automation_error",
        "message": "Masaüstü otomasyonu güvenli biçimde tamamlanamadı.",
    }


def test_clock_alarm_validation_and_result() -> None:
    capability = WindowsDesktopCapability()
    assert asyncio.run(capability.create_clock_alarm(hour=24, minute=0, label="test"))["code"] == "invalid_time"
    with (
        patch.object(capability, "_clock_is_open", return_value=False),
        patch.object(capability, "_open_clock", return_value=True),
        patch.object(capability, "_run", return_value={"ok": True, "code": "created"}) as run,
    ):
        result = asyncio.run(capability.create_clock_alarm(hour=7, minute=5, label="  Günaydın   Ömer  "))
    assert result["ok"] is True
    assert any(call.args[-1] == "Günaydın Ömer" for call in run.call_args_list)


def test_clock_alarm_cleanup_uses_exact_sanitized_label() -> None:
    capability = WindowsDesktopCapability()
    assert asyncio.run(capability.delete_clock_alarm(label="   "))["code"] == "invalid_label"
    with (
        patch.object(capability, "_clock_is_open", return_value=False),
        patch.object(capability, "_open_clock", return_value=True),
        patch.object(capability, "_run", return_value={"ok": True, "code": "deleted"}) as run,
    ):
        result = asyncio.run(capability.delete_clock_alarm(label="  Hoolo   doğrulama  "))
    assert result["code"] == "deleted"
    assert any(call.args[-1] == "Hoolo doğrulama" for call in run.call_args_list)


def test_browser_tab_boundary_rejects_unknown_browser_and_sanitizes_query() -> None:
    capability = WindowsDesktopCapability()
    assert asyncio.run(capability.list_browser_tabs("opera"))["code"] == "app_not_allowed"
    with patch.object(capability, "_run", return_value={"ok": True, "code": "tab_focused"}) as run:
        result = asyncio.run(capability.focus_browser_tab("edge", query="  HBO   Max  "))
    assert result["ok"] is True
    assert run.call_args.args[-1] == "HBO Max"
    with patch.object(capability, "_run", return_value={"ok": True, "tabs": []}) as run:
        assert asyncio.run(capability.list_browser_tabs("chrome"))["ok"] is True
    assert run.call_args.args == ("-Action", "browser_tabs", "-App", "chrome")


def test_browser_tab_action_uses_privacy_gated_capability() -> None:
    with patch(
        "actions.browser_tabs.desktop_capability.list_browser_tabs",
        new=AsyncMock(return_value={"ok": True, "tabs": [{"title": "Hoolo", "selected": True}]}),
    ):
        result = asyncio.run(browser_tab_control("list", "edge"))
    assert '"title": "Hoolo"' in result


def test_human_verification_surfaces_are_fail_closed() -> None:
    message = human_verification_denial(
        "browser_tab_control",
        {"action": "focus", "browser": "edge", "title": "reCAPTCHA doğrulama kodu"},
    )
    assert message is not None and "Hoolo CAPTCHA" in message
    assert human_verification_denial("browser_tab_control", {"title": "Hoolo dokümantasyonu"}) is None
    assert human_verification_denial("get_weather", {"city": "Mfa"}) is None


def test_clock_action_uses_capability_boundary() -> None:
    with patch(
        "actions.clock.desktop_capability.create_clock_alarm",
        new=AsyncMock(return_value={"ok": True, "code": "created"}),
    ):
        assert "07:00" in asyncio.run(windows_clock_alarm(7, 0, "Günaydın"))


def test_only_supported_browsers_are_resolved() -> None:
    assert resolve_browser(" Microsoft Edge ") == ("edge", "Microsoft Edge")
    assert resolve_browser("chrome & whoami") is None


def test_clock_opened_by_the_user_stays_open() -> None:
    capability = WindowsDesktopCapability()
    with (
        patch.object(capability, "_clock_is_open", return_value=True),
        patch.object(capability, "_open_clock") as open_clock,
        patch.object(capability, "_run", return_value={"ok": True, "alarms": []}) as run,
    ):
        asyncio.run(capability.list_clock_alarms())
    open_clock.assert_not_called()
    assert [call.args[1] for call in run.call_args_list] == ["clock_list"]
