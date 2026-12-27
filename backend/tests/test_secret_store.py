from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.secret_store import migrate_env_secrets, migrate_file_secret, migrate_json_secrets, write_secret


class MemorySecretStore:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def read(self, name: str) -> str | None:
        return self.values.get(name)

    def write(self, name: str, value: str) -> None:
        self.values[name] = value

    def delete(self, name: str) -> None:
        self.values.pop(name, None)


def test_env_migration_removes_only_verified_secret_lines(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("HOOLO_GEMINI_API_KEY=secret\nHOOLO_LLM_PROVIDER=gemini_flash\n", encoding="utf-8")
    store = MemorySecretStore()

    report = migrate_env_secrets(env, {"HOOLO_GEMINI_API_KEY": "gemini-api-key"}, store=store)

    assert report.migrated == ("gemini-api-key",)
    assert store.read("gemini-api-key") == "secret"
    assert "secret" not in env.read_text(encoding="utf-8")
    assert "HOOLO_LLM_PROVIDER=gemini_flash" in env.read_text(encoding="utf-8")


def test_failed_verification_preserves_plaintext_source(tmp_path: Path) -> None:
    class BrokenStore(MemorySecretStore):
        def read(self, name: str) -> str | None:
            return "different"

    env = tmp_path / ".env"
    env.write_text("HOOLO_GEMINI_API_KEY=preserve-me\n", encoding="utf-8")

    with pytest.raises(Exception, match="doğrulanamadı"):
        migrate_env_secrets(env, {"HOOLO_GEMINI_API_KEY": "gemini-api-key"}, store=BrokenStore())

    assert "preserve-me" in env.read_text(encoding="utf-8")


def test_json_token_moves_to_store_only_after_validation(tmp_path: Path) -> None:
    token = tmp_path / "token.json"
    token.write_text(json.dumps({"refresh_token": "secret"}), encoding="utf-8")
    store = MemorySecretStore()

    value = migrate_file_secret("gmail-oauth", token, store=store)

    assert json.loads(value or "{}") == {"refresh_token": "secret"}
    assert not token.exists()
    assert store.read("gmail-oauth") == value


def test_leftover_plaintext_token_is_removed_even_if_vault_entry_exists(tmp_path: Path) -> None:
    token = tmp_path / "token.json"
    token.write_text(json.dumps({"refresh_token": "new"}), encoding="utf-8")
    store = MemorySecretStore()
    store.write("gmail-oauth", json.dumps({"refresh_token": "old"}))

    value = migrate_file_secret("gmail-oauth", token, store=store)

    assert json.loads(value or "{}") == {"refresh_token": "new"}
    assert not token.exists()
    assert json.loads(store.read("gmail-oauth") or "{}") == {"refresh_token": "new"}


def test_legacy_settings_json_keeps_non_secret_fields(tmp_path: Path) -> None:
    config = tmp_path / "api_keys.json"
    config.write_text(json.dumps({"gemini_api_key": "secret", "assistant_name": "Hoolo"}), encoding="utf-8")
    store = MemorySecretStore()

    report = migrate_json_secrets(config, {"gemini_api_key": "gemini-api-key"}, store=store)

    assert report.migrated == ("gemini-api-key",)
    assert json.loads(config.read_text(encoding="utf-8")) == {"assistant_name": "Hoolo"}


def test_oversized_or_empty_values_are_rejected_before_native_store() -> None:
    store = MemorySecretStore()
    with pytest.raises(ValueError):
        write_secret("empty", "", store=store)
