from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

import main
from config.settings import Settings
from memory.db import MIGRATIONS
from memory.recovery import (
    DatabaseRecoveryError,
    create_verified_backup,
    prepare_database,
    verify_database,
)


def _create_database(path: Path, value: str) -> None:
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE sample(value TEXT NOT NULL)")
        connection.execute("INSERT INTO sample(value) VALUES (?)", (value,))
        connection.commit()


def test_verified_backup_is_consistent_and_retention_is_bounded(tmp_path: Path) -> None:
    database = tmp_path / "hoolo.db"
    backups = tmp_path / "backups"
    _create_database(database, "koru")

    created = [create_verified_backup(database, backups, keep=2) for _ in range(3)]

    assert created[-1].exists()
    assert len(list(backups.glob("hoolo-*.db"))) == 2
    assert verify_database(created[-1]) == (True, "ok")


def test_corrupt_database_is_quarantined_and_latest_valid_backup_restored(tmp_path: Path) -> None:
    database = tmp_path / "hoolo.db"
    backups = tmp_path / "backups"
    _create_database(database, "yedek")
    backup = create_verified_backup(database, backups)
    database.write_bytes(b"not a sqlite database")

    report = prepare_database(database, backups)

    assert report.restored_from == backup
    assert report.quarantined_to is not None
    assert (report.quarantined_to / "hoolo.db").read_bytes() == b"not a sqlite database"
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone()[0] == "yedek"


def test_corrupt_database_without_backup_fails_closed_and_preserves_file(tmp_path: Path) -> None:
    database = tmp_path / "hoolo.db"
    contents = b"broken but preserved"
    database.write_bytes(contents)

    with pytest.raises(DatabaseRecoveryError, match="yedek bulunamadı"):
        prepare_database(database)

    assert database.read_bytes() == contents


def test_the_backup_comes_first_only_when_the_schema_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []
    settings = Settings()
    monkeypatch.setattr(Settings, "db_path", tmp_path / "hoolo.db")
    monkeypatch.setattr(main, "init_db", lambda path: order.append("open"))
    monkeypatch.setattr(main, "back_up", lambda path: order.append("backup"))
    monkeypatch.setattr(main, "back_up_in_background", lambda path: order.append("backup later"))

    main.prepare_storage(settings)
    assert order == ["open"]

    with closing(sqlite3.connect(settings.db_path)) as connection:
        connection.execute("CREATE TABLE schema_version (version INTEGER NOT NULL)")
        connection.execute("INSERT INTO schema_version VALUES (1)")
        connection.commit()
        order.clear()
        main.prepare_storage(settings)
        assert order == ["backup", "open"]

        connection.execute("UPDATE schema_version SET version = ?", (len(MIGRATIONS),))
        connection.commit()
        order.clear()
        main.prepare_storage(settings)
        assert order == ["open", "backup later"]
