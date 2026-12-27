from __future__ import annotations

import subprocess

from core.codex_workspace import capture_workspace_snapshot, changed_by_task, redact_codex_output


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def test_snapshot_detects_only_changes_after_baseline(tmp_path) -> None:
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "hoolo@example.invalid")
    _git(tmp_path, "config", "user.name", "Hoolo Test")
    tracked = tmp_path / "tracked.txt"
    tracked.write_text("ilk", encoding="utf-8")
    _git(tmp_path, "add", "tracked.txt")
    _git(tmp_path, "commit", "-m", "initial")
    dirty = tmp_path / "dirty.txt"
    dirty.write_text("önceden kirli", encoding="utf-8")
    before = capture_workspace_snapshot(tmp_path)

    dirty.write_text("görev değiştirdi", encoding="utf-8")
    tracked.write_text("görev değiştirdi", encoding="utf-8")
    after = capture_workspace_snapshot(tmp_path)

    assert changed_by_task(before, after) == ["dirty.txt", "tracked.txt"]
    assert before.head == after.head


def test_redaction_masks_common_secrets_and_limits_output() -> None:
    value = "api_key=super-secret-value token: abcdefghijklmnop sk-abcdefghijklmnop"
    redacted = redact_codex_output(value, limit=80)
    assert "super-secret-value" not in redacted
    assert "sk-abcdefghijklmnop" not in redacted
    assert "[REDACTED]" in redacted
