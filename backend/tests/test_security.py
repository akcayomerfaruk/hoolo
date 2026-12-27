import json
import unittest

from core.security import (
    valid_auth_message,
    valid_bearer_token,
    validate_external_url,
    validate_shell_command,
)

APP_MAP = {"calculator": "calc.exe", "notepad": "notepad.exe"}


class WebSocketAuthenticationTests(unittest.TestCase):
    def test_accepts_exact_token(self) -> None:
        raw = json.dumps({"type": "auth", "payload": {"token": "secret"}})
        self.assertTrue(valid_auth_message(raw, "secret"))

    def test_rejects_missing_or_wrong_token(self) -> None:
        self.assertFalse(valid_auth_message("{}", "secret"))
        raw = json.dumps({"type": "auth", "payload": {"token": "wrong"}})
        self.assertFalse(valid_auth_message(raw, "secret"))

    def test_accepts_only_exact_bearer_token(self) -> None:
        self.assertTrue(valid_bearer_token("Bearer secret", "secret"))
        self.assertFalse(valid_bearer_token("Bearer wrong", "secret"))
        self.assertFalse(valid_bearer_token("secret", "secret"))
        self.assertFalse(valid_bearer_token(None, "secret"))
        self.assertFalse(valid_bearer_token("Bearer secret", ""))


class ShellPolicyTests(unittest.TestCase):
    def test_allows_single_read_only_command(self) -> None:
        allowed, _ = validate_shell_command("Get-Process")
        self.assertTrue(allowed)

    def test_rejects_chaining_and_unlisted_commands(self) -> None:
        self.assertFalse(validate_shell_command("Get-Process; Remove-Item x")[0])
        self.assertFalse(validate_shell_command("Remove-Item x")[0])
        self.assertFalse(validate_shell_command("powershell -EncodedCommand AAAA")[0])


class ExternalUrlPolicyTests(unittest.TestCase):
    def test_accepts_and_normalizes_public_https_domain(self) -> None:
        valid, reason, normalized = validate_external_url("example.com/path#private-fragment")
        self.assertTrue(valid, reason)
        self.assertEqual(normalized, "https://example.com/path")

    def test_rejects_local_private_and_credential_urls(self) -> None:
        for value in (
            "http://localhost:8555",
            "http://127.0.0.1/private",
            "http://192.168.1.20",
            "https://user:pass@example.com",
            "file:///etc/passwd",
        ):
            self.assertFalse(validate_external_url(value)[0], value)


if __name__ == "__main__":
    unittest.main()
