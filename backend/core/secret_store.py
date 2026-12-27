"""Windows Credential Manager backed secret storage and safe legacy migration."""

from __future__ import annotations

import ctypes
import json
import os
import re
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from core.messages import text

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168
MAX_CREDENTIAL_BLOB_SIZE = 2560
TARGET_PREFIX = "OmerFaruk.Hoolo/"


class SecretStoreError(RuntimeError):
    pass


class SecretStore(Protocol):
    def read(self, name: str) -> str | None: ...
    def write(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...


class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


class WindowsCredentialStore:
    """Minimal ctypes wrapper around the current user's Credential Manager vault."""

    def __init__(self, prefix: str = TARGET_PREFIX) -> None:
        if os.name != "nt":
            raise SecretStoreError(
                text(
                    "Windows Credential Manager yalnızca Windows üzerinde kullanılabilir.",
                    "The Windows password vault only exists on Windows.",
                )
            )
        self.prefix = prefix
        self._advapi32 = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
        self._advapi32.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIALW), wintypes.DWORD]
        self._advapi32.CredWriteW.restype = wintypes.BOOL
        self._advapi32.CredReadW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(ctypes.POINTER(CREDENTIALW)),
        ]
        self._advapi32.CredReadW.restype = wintypes.BOOL
        self._advapi32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self._advapi32.CredDeleteW.restype = wintypes.BOOL
        self._advapi32.CredFree.argtypes = [ctypes.c_void_p]
        self._advapi32.CredFree.restype = None

    def _target(self, name: str) -> str:
        if not re.fullmatch(r"[a-z0-9._-]{1,100}", name):
            raise ValueError("Geçersiz credential adı.")
        return f"{self.prefix}{name}"

    def read(self, name: str) -> str | None:
        credential_pointer = ctypes.POINTER(CREDENTIALW)()
        if not self._advapi32.CredReadW(self._target(name), CRED_TYPE_GENERIC, 0, ctypes.byref(credential_pointer)):
            error = ctypes.get_last_error()
            if error == ERROR_NOT_FOUND:
                return None
            raise SecretStoreError(
                text(
                    f"Credential okunamadı (Windows hata kodu {error}).",
                    f"The password vault could not be read (Windows error {error}).",
                )
            )
        try:
            credential = credential_pointer.contents
            raw = ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize)
            return raw.decode("utf-8")
        finally:
            self._advapi32.CredFree(credential_pointer)

    def write(self, name: str, value: str) -> None:
        if not isinstance(value, str) or not value:
            raise ValueError("Boş credential kaydedilemez.")
        encoded = value.encode("utf-8")
        if len(encoded) > MAX_CREDENTIAL_BLOB_SIZE:
            raise ValueError("Credential Windows boyut sınırını aşıyor.")
        blob = (ctypes.c_ubyte * len(encoded)).from_buffer_copy(encoded)
        credential = CREDENTIALW(
            Flags=0,
            Type=CRED_TYPE_GENERIC,
            TargetName=self._target(name),
            Comment="Hoolo kişisel asistan credential kaydı",
            CredentialBlobSize=len(encoded),
            CredentialBlob=ctypes.cast(blob, ctypes.POINTER(ctypes.c_ubyte)),
            Persist=CRED_PERSIST_LOCAL_MACHINE,
            UserName="Hoolo",
        )
        if not self._advapi32.CredWriteW(ctypes.byref(credential), 0):
            raise SecretStoreError(
                text(
                    f"Credential yazılamadı (Windows hata kodu {ctypes.get_last_error()}).",
                    f"The password vault could not be written (Windows error {ctypes.get_last_error()}).",
                )
            )

    def delete(self, name: str) -> None:
        if self._advapi32.CredDeleteW(self._target(name), CRED_TYPE_GENERIC, 0):
            return
        error = ctypes.get_last_error()
        if error != ERROR_NOT_FOUND:
            raise SecretStoreError(
                text(
                    f"Credential silinemedi (Windows hata kodu {error}).",
                    f"The entry could not be deleted from the password vault (Windows error {error}).",
                )
            )


def default_secret_store() -> SecretStore | None:
    if os.name != "nt":
        return None
    try:
        return WindowsCredentialStore(os.getenv("HOOLO_CREDENTIAL_PREFIX") or TARGET_PREFIX)
    except (OSError, SecretStoreError):
        return None


def read_secret(name: str, *, store: SecretStore | None = None) -> str | None:
    selected = store if store is not None else default_secret_store()
    return selected.read(name) if selected else None


def write_secret(name: str, value: str, *, store: SecretStore | None = None) -> None:
    if not isinstance(value, str) or not value:
        raise ValueError("Boş credential kaydedilemez.")
    if len(value.encode("utf-8")) > MAX_CREDENTIAL_BLOB_SIZE:
        raise ValueError("Credential Windows boyut sınırını aşıyor.")
    selected = store if store is not None else default_secret_store()
    if selected is None:
        raise SecretStoreError(
            text("Windows Credential Manager kullanılamıyor.", "The Windows password vault is not available.")
        )
    selected.write(name, value)
    if selected.read(name) != value:
        raise SecretStoreError(
            text("Credential yazıldıktan sonra doğrulanamadı.", "The key could not be verified after saving.")
        )


def delete_secret(name: str, *, store: SecretStore | None = None) -> None:
    selected = store if store is not None else default_secret_store()
    if selected is not None:
        selected.delete(name)


@dataclass(frozen=True)
class MigrationReport:
    migrated: tuple[str, ...] = ()


def migrate_env_secrets(path: Path, mapping: dict[str, str], *, store: SecretStore) -> MigrationReport:
    """Move selected dotenv values only after a verified vault write."""
    if not path.exists():
        return MigrationReport()
    original = path.read_text(encoding="utf-8")
    updated = original
    migrated: list[str] = []
    for env_name, secret_name in mapping.items():
        match = re.search(rf"(?m)^{re.escape(env_name)}=(.*)$", updated)
        if not match or not match.group(1).strip():
            continue
        value = match.group(1).strip().strip('"').strip("'")
        write_secret(secret_name, value, store=store)
        updated = re.sub(rf"(?m)^{re.escape(env_name)}=.*(?:\n|$)", "", updated)
        migrated.append(secret_name)
    if updated != original:
        temporary = path.with_suffix(path.suffix + ".credential-migration.tmp")
        temporary.write_text(updated, encoding="utf-8")
        temporary.replace(path)
    return MigrationReport(tuple(migrated))


def migrate_json_secrets(path: Path, mapping: dict[str, str], *, store: SecretStore) -> MigrationReport:
    """Remove legacy JSON fields only after each value is verified in the vault."""
    if not path.exists():
        return MigrationReport()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Credential ayar dosyası nesne olmalı.")
    migrated: list[str] = []
    for field_name, secret_name in mapping.items():
        value = data.get(field_name)
        if not isinstance(value, str) or not value:
            continue
        write_secret(secret_name, value, store=store)
        data.pop(field_name, None)
        migrated.append(secret_name)
    if migrated:
        temporary = path.with_suffix(path.suffix + ".credential-migration.tmp")
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
    return MigrationReport(tuple(migrated))


def migrate_file_secret(name: str, path: Path, *, store: SecretStore | None = None) -> str | None:
    selected = store if store is not None else default_secret_store()
    if selected is None:
        return path.read_text(encoding="utf-8") if path.exists() else None
    if path.exists():
        value = path.read_text(encoding="utf-8")
        json.loads(value)
        write_secret(name, value, store=selected)
        path.unlink()
        return value
    return selected.read(name)


def read_json_secret(name: str, legacy_path: Path) -> dict | None:
    value = migrate_file_secret(name, legacy_path)
    if value is None:
        return None
    parsed = json.loads(value)
    return parsed if isinstance(parsed, dict) else None


def write_json_secret(name: str, value: dict) -> None:
    serialized = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
    write_secret(name, serialized)


def json_secret_available(name: str, legacy_path: Path) -> bool:
    """Report readiness without migrating or returning the secret value."""
    try:
        stored = read_secret(name)
    except SecretStoreError:
        stored = None
    if stored is not None:
        try:
            return isinstance(json.loads(stored), dict)
        except (TypeError, ValueError):
            return False
    if not legacy_path.exists():
        return False
    try:
        return isinstance(json.loads(legacy_path.read_text(encoding="utf-8")), dict)
    except (OSError, TypeError, ValueError):
        return False
