import os
import tempfile
import unittest
from pathlib import Path

from config.settings import Settings
from core.codex_policy import CodexPolicyError, authorize_codex_readonly, configured_codex_roots


class CodexPolicyTests(unittest.TestCase):
    def test_worker_is_disabled_and_has_no_paid_fallback_by_default(self) -> None:
        settings = Settings()
        self.assertFalse(settings.codex_enabled)
        self.assertFalse(settings.codex_allow_api_billing)
        self.assertEqual(settings.codex_allowed_roots, "")

    def test_authorizes_only_existing_directory_below_allowlisted_root(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "project"
            child = root / "package"
            sibling = Path(temp_dir) / "other"
            child.mkdir(parents=True)
            sibling.mkdir()
            settings = Settings(codex_enabled=True, codex_allowed_roots=str(root))

            scope = authorize_codex_readonly(settings, child)
            self.assertEqual(scope.working_directory, child.resolve())

            with self.assertRaises(CodexPolicyError):
                authorize_codex_readonly(settings, sibling)

    def test_empty_invalid_and_duplicate_roots_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir).resolve()
            settings = Settings(
                codex_enabled=True,
                codex_allowed_roots=os.pathsep.join((str(root), "missing-root", str(root))),
            )
            self.assertEqual(configured_codex_roots(settings), (root,))

    def test_disabled_worker_and_missing_allowlist_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(CodexPolicyError):
                authorize_codex_readonly(Settings(), temp_dir)
            with self.assertRaises(CodexPolicyError):
                authorize_codex_readonly(Settings(codex_enabled=True), temp_dir)
